"""已收录条目的档案片。Python 分配镜数与依据，模型按编号写作，交回全片审校。"""

import hashlib
import io
import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from PIL import Image

from .curated import beat
from .continuity import focus
from . import prose
from .discovery import NMC, clean, client, official, page
from .narrative import allocate, brief, compose_lines, refine, valid_line
from .settings import Blocked, save


def bind_plate(pack, folder, log):
    """从相同摘要的国博条目中读取与标题一致的图库项，不执行站点脚本。"""
    meta = next(
        (
            s
            for s in pack["sources"].values()
            if s.get("sha256") == pack["knowledge"]["admission"]["sha256"]
        ),
        None,
    )
    if not meta or not official(NMC, meta["url"]):
        return
    try:
        url = meta["url"]
        with client() as c:
            doc = page(c, url)
            soup = BeautifulSoup(doc, "html.parser")
            if hashlib.sha256(doc).hexdigest() != meta["sha256"]:
                raise Blocked("馆藏正文已更新")
            pictures = re.findall(
                r"""data-src=['"](\./P\d+\.jpg)['"]\s+data-caption=['"]([^'"]+)['"]""",
                str(soup.select_one(".cp_list_l")),
            )
            candidates = [
                urljoin(url, link)
                for link, name in pictures
                if clean(name) == clean(pack["title"])
            ]
            if len(candidates) != 1:
                raise Blocked("未唯一定位同名馆藏图片")
            image_url = candidates[0]
            data = page(c, image_url)
            with Image.open(io.BytesIO(data)) as im:
                if (
                    im.format != "JPEG"
                    or min(im.size) < 200
                    or im.width * im.height > 20000000
                ):
                    raise Blocked("图片尺寸或类型异常")
                im.verify()
        path = folder / "collection.jpg"
        path.write_bytes(data)
        pack["official_photo"] = dict(
            source=url,
            url=image_url,
            publisher=meta["publisher"],
            sha256=hashlib.sha256(data).hexdigest(),
        )
        save(folder / "dossier.json", pack)
        log("source", "已绑定国博同名馆藏摄影 · 保留原图与摘要")
    except (ValueError, OSError, httpx.HTTPError, Image.DecompressionBombError):
        log("warning", "无法验证对应的机构原图，仅展示可核对的资料卡。")


def bind_lines(shots, active, agent):
    """先定位本镜实际引用，再由另一角色审查是否真的支持。编目不具备批准权。"""
    for offset in range(0, len(shots), 10):
        batch = shots[offset : offset + 10]
        lines = {str(i): s["lines"][0]["text"] for i, s in enumerate(batch, offset + 1)}
        for _ in range(3):
            result = agent.ask(
                "逐镜证据编目员",
                "对照本件核准资料，给每句台词选择能支持它的最少编号，最直接的一条在前。"
                "涉及多个对象或部位的关系时，分别引用所有相关依据，不可截断；不要增加无关依据。"
                "若一镜涉及多个细节，要逐个覆盖。问题或观察引导分别列出各观察对象与提问前提所需的编号。若某部分无依据，只列最相关的编号，交由复核员判退。"
                '输出JSON对象，键必须且仅为给定镜号，值为非空编号数组，如 {"1":["K2","K1"]}。',
                {"核准资料": active, "逐镜台词": lines},
                1200,
            )
            if (
                isinstance(result, dict)
                and set(result) == set(lines)
                and all(
                    isinstance(v, list)
                    and v
                    and all(isinstance(k, str) and k in active for k in v)
                    and len(set(v)) == len(v)
                    for v in result.values()
                )
            ):
                for key, s in zip(lines, batch):
                    s["evidence"] = result[key]
                    s["primary_fact"] = result[key][0]
                break
        else:
            raise Blocked("逐镜证据未能对齐本件核准资料，暂停创作。")


def prepare_images(b, pack, agent, folder):
    strict=getattr(b,"strict_gallery",False)
    if b.auto_research and not pack.get("official_photo"):
        bind_plate(pack, folder, agent.log)
    if b.auto_research and getattr(agent,"current",None)=="deepseek":
        from .atlas import collect
        collect(pack,folder,agent.log,strict)
    elif strict:
        raise Blocked("严格图像核验需要开启自动检索并选择 DeepSeek。")


def script(b, pack, d, agent, folder):
    if not pack.get("gallery"):
        prepare_images(b,pack,agent,folder)
    task = brief(pack, d, b.duration)
    if d.get("required"):
        task["故事分镜优化"]=True
        task["本题核心编号"]=list(dict.fromkeys(i for q in d["required"] for i in q["ids"]))
    if pack.get("gallery"):
        task["已核图版"]=[{k:row[k] for k in ("id","kind","view")} for row in pack["gallery"]]
        task["声音写作"]="只讲器物和它见证的事，图片用于摄影。避免在旁白里讲照片、图版、取景操作或制作流程。不要把编剧的工作说明写进台词。"
        task["声音写作"]+="视角以已核图版为准。只有一面时，目光可以循轮廓移动，不能说绕到背面、换个侧面或翻转实物。首镜问观众看见什么，片尾再揭示具体名称。"
        task["听众"]={"主视角":task["主视角"],"辅视角":task["辅视角"],"讲解深度":task["讲解深度"]}
        task["存疑字段"]=[item["field"] for item in pack["knowledge"]["admission"].get("disputes",[])]
    if pack.get("knowledge", {}).get("admission"):
        import math

        count = max(len(task["镜号"]), math.ceil(b.duration / 9.6))
        task["镜号"] = [str(n + 1) for n in range(count)]
        task["口播预算"] = prose.budget(b.duration, count)
        archives = sorted(folder.glob("writing-attempt-*/reason.json"))
        if archives:
            from .settings import load

            task["上一稿未通过的原因"] = load(archives[-1])["reason"]
            task["重编次数"] = len(archives)
            records = sorted(archives[-1].parent.glob("editing-*.json"))
            if records:
                task["修订线索"] = [
                    r["reason"][:130]
                    for row in load(records[-1])[-2:]
                    for r in row["checks"]
                    if r["status"] == "退回"
                ][:6]
    if getattr(b, "reuse", False) and "口播预算" in task:
        from .recovery import recover

        lines = recover(folder, pack, task, agent.log)
        if lines:
            return storyboard(lines, task["本段依据"], pack, d, agent, folder)
    task["要点"] = focus(agent, task)
    save(folder / "writing-input.json", task)
    from .storyline import plan
    designed=task.get("已核图版") and plan(agent,task)
    if designed:
        agent.log("review","已按观众问题与实物图版完成故事设计，片尾独立证据覆盖全部子问题")
    if not designed:
        task["逐镜主依据"] = allocate(agent, task)
    if not designed and "片尾专用依据" in task:
        from .beats import arc

        task["故事设计"] = arc(agent, task)
        task["逐镜可讲内容"] = {
            k: [task["本段依据"][v] for v in task["片尾专用依据"].get(k, [fid])]
            for k, fid in task["逐镜主依据"].items()
        }
        task["共用前提"] = [task["本段依据"][k] for k in task["分配记录"]["共用前提"]]
        agent.log(
            "review",
            task["分配记录"]["方式"] + " · 已为片尾三镜预留独立依据，覆盖全部子问题",
        )
    relevant = task["本段依据"]
    if "片尾专用依据" in task:
        task["末段回应分工"] = {
            key: {
                "子问题": point["问题"],
                "预留镜号与依据": {
                    shot: [ref for ref in group if ref in point["相关依据"]]
                    for shot, group in task["片尾专用依据"].items()
                    if set(group) & set(point["相关依据"])
                },
            }
            for key, point in task["要点"].items()
        }
        task["逐镜建议口播字数"] = prose.rhythm(task)
        task["听众"] = {k: task[k] for k in ("主视角", "辅视角", "讲解深度")}
    save(folder / "writing-input.json", task)
    initial = compose_lines(agent, task)
    save(folder / "first-script.json", initial)
    if "口播预算" in task:
        initial = prose.polish(agent, initial, task, valid_line)
        save(folder / "literary-script.json", initial)
        from .weave import weave

        fixed = None if designed else weave(agent, task, initial, valid_line)
        if fixed:
            save(folder / "woven.json", fixed)
        initial = prose.grounded(agent, fixed or initial, task, valid_line)
        agent.log(
            "review",
            "原位嵌入核准陈述，复核整稿" if fixed else "长句转入逐镜非虚构定稿",
        )
        save(folder / "grounded-script.json", initial)
        if task.get("故事分镜优化"):
            from .diction import polish as language_pass
            initial = language_pass(agent, initial, task, valid_line, folder)
    lines, _ = refine(
        agent,
        initial.copy(),
        relevant,
        task=task,limit=8 if task.get("已核图版") else 5,
        record=lambda rows: save(folder / "editing-0.json", rows),
    )
    if "铭文字数" in task.get("存疑字段",[]) and any(re.search(r"(?<![第\d一二三四五六七八九十百千])(?:\d{2,}|[一二三四五六七八九十百千]*[十百千][一二三四五六七八九十百千]*)\s*个?字",s) for s in lines):
        raise Blocked("不同来源所载铭文字数冲突，须去掉具体字数")
    return storyboard(lines, relevant, pack, d, agent, folder)


def storyboard(lines, relevant, pack, d, agent, folder):
    labels = ["从问题出发", "细读馆藏", "追踪细节", "回到问题"]
    tones = ["好奇", "平静", "轻快", "坚定"]
    shots = []
    plate = "official_photo" in pack
    for i, line in enumerate(lines):
        act = i * 4 // len(lines)
        number = i - (len(lines) * act + 3) // 4 + 1
        shots.append(
            beat(
                labels[act] + " · " + str(number),
                "史实",
                " ".join(relevant),
                line,
                "archive",
                "collection" if plate else "record",
                "同名馆藏原图与对应的核准陈述" if plate else "核准的馆藏陈述与来源",
                "按讲解顺序展开证据编号与出处",
                "等比取景" if plate else "固定机位",
                "展厅环境音",
                tones[act],
                chapter=act,
            )
        )
        shots[-1]["seconds"] = narration_weight(line)
    save(folder / "draft.json", shots)
    bind_lines(shots, relevant, agent)
    d["method"] = "依次观察并比较已核验的细节，逐镜显示出处，最后回到观众的问题。"
    return pack["title"][:16], shots, "馆藏档案纪实"


def narration_weight(line):
    # 由 timeline 归一到总时长，长句不再被一概压到九秒内。
    return (
        1.45
        + 0.30 * len(re.sub(r"[^\w]", "", line))
        + 0.15 * len(re.findall("[，。！？；、]", line))
    )
