"""国博阳陵虎符。原图绑定与剧情的分工在编剧前确定。"""

import re

from ..knowledge import KB
from ..settings import ROOT, Blocked
from .control import digest, identity

_record = KB["cases"]["tally"]
PAGE = KB["sources"]["NMC"]["url"]
IMAGE = "https://www.chnmuseum.cn/zp/zpml/csp/202008/P020221111437052759846.jpg"
SHA = "c8676581ba315c586b797d8774f0c98048d199287ad796ce3091f3ed5c15a5e8"
PHOTO = ROOT / "media/yangling/nmc.jpg"
FACTS = [(i, kind, angle, claim, note) for i, _, kind, angle, claim, note in _record["facts"]]


def validate():
    if not PHOTO.is_file() or digest(PHOTO) != SHA:
        raise Blocked("阳陵虎符国博原图缺失或摘要不符，禁止用生成图代替。")


def bind(pack):
    validate()
    pack["artifact_ref"] = dict(
        name="阳陵虎符", source=PAGE, url=IMAGE, sha256=SHA, method="国博原图等比取景，沿可见接缝分合示意"
    )


# 这些是沿国博图可执行的摄影指令。编号同时约束对白、运动和成片复查。
STEPS = {
    "bring": ("右符入场", "使臣所持右半从画面右下靠近左半，两半保持间距", "Y3"),
    "inspect": ("循金读篆", "近摄沿错金铭文向虎首滑行，两侧铭文与接缝可见", "Y2"),
    "compare": ("两侧对验", "两半分开可见，横向偏差逐渐消失，面对面对准后停住，仍留间隙", "Y4"),
    "meet": ("合符", "从明显间隙开始，两半沿原接缝相向合拢，严密贴合后保持完整卧虎", "Y4"),
    "reveal": ("物证", "从错金近景拉远，完整展示虎首、背部铭文、足与卷尾", "Y1"),
}


def layout(n):
    idx = [max(2, round(n * f)) for f in (0.15, 0.4, 0.6, 0.75, 1)]
    return dict(zip(idx, STEPS))


def schedule(count, act):
    a = round(count * act / 4)
    b = round(count * (act + 1) / 4)
    return [(k, layout(count).get(k)) for k in range(a + 1, b + 1)]


UNSUPPORTED = re.compile(
    r"断痕|金丝|瑕疵|暗号|修补|印泥|缺口|接头|刻错|划痕|放大|金线|笔画|十万|烽火|虎头对|左边在皇|右边在阳陵|裂痕|"
    r"(?:铭文|错金|篆字).{0,8}(?:连成一线|连成一条|拼成一句|跨缝相连)|"
    r"(?:左半.{0,4}(?:带回|送回|归还朝廷)|(?:带回|带走|送回)(?:了)?左半|右半.{0,4}(?:我留下|归守将|留在阳陵)|左右互换)"
)


def fact_guard(line, field):
    """在大纲和逐镜阶段使用同一组证据约束，指出需要重写的位置。"""
    hit = UNSUPPORTED.search(re.sub(r"\s+", "", line))
    if hit:
        raise ValueError(
            f"{field}出现「{hit.group()}」。重写该段，删除无据细节。只写右在朝廷、左在阳陵、两侧同文、验合调兵，紧迫感来自两人私事。"
        )


def check_treatment(tr):
    for n, act in enumerate(tr["acts"], 1):
        fact_guard(act, f"第{n}幕大纲")
    for k in ("theme", "method", "followup"):
        fact_guard(tr.get(k, ""), "导演说明")
    for r in tr["cast"].values():
        fact_guard(r["want"], "角色动机")


def direction(ctx):
    ctx["大纲校验"] = (
        "大纲每幕一句，只写冲突、人物选择和情绪变化，不预写对白、运镜、持物手势或阵前战事。"
        "禁写烽火、具体军情、暗号、金线拼接、两侧铭文连成一线、合后双方互换或带走哪一半。"
        "理由来自两人之间具体的生活牵挂。守将保管左半，使臣奉命带来右半。"
        "两侧各有完整铭文。错金是工艺，不许另造验真条件。"
    )
    ctx["美术和动作约束"] = (
        "秦代阳陵城门内的木构值房，日光从窗外照射。依次写使臣与阳陵守将两位虚构成年普通人。使臣年轻，守将年长，两人名字及面貌差异鲜明，秦人束发着交领古装，衣装素净，空手，不佩物件。"
    )
    ctx["编剧条件"] = (
        "从两个人之间的一件私事写起，赋予选择以代价，让他们说人话。第一幕使臣带来右半，第二幕认出相同文字但不能凭文字或交情出兵，第三幕对准并合验，第四幕人物作出选择并回到实物。动作按既定顺序。严禁把道具或对话说成历史记录。"
    )
    ctx["文物拍摄"] = {k: v[1] for k, v in STEPS.items()}
    ctx["人物连续性"] = (
        "角色表第一人固定为年轻使臣，第二人为年长守将。关系用一段两人共有的生活记忆来写，避免师父、父亲等称谓和亲属错置。每幕发生新变化，绝不复述前一幕。所有人物都在值房对话。"
    )


def fixed_cast(tr):
    if len(tr["cast"]) != 2:
        raise ValueError("需要使臣和守将两名角色")
    check_treatment(tr)
    for r, role in zip(tr["cast"].values(), ("朝廷派来的年轻使臣，持右半", "阳陵年长守将，保管左半")):
        r["identity"] = role
        r["look"] = (
            "，".join(
                p
                for p in re.split("[，。；]", r["look"])
                if not re.search("手持|拿|符|兵器|握|执|佩剑|捧|腰挂", p)
            )
            + "，双手空着"
        )
    tr["world"] = "秦代阳陵，木构值房内，暗褐木墙前，窗外斜入柔和日光，空气中有微尘，发髻与交领古衣。"
    tr["method"] += "。人物反打和国博实物微距交替，带来、比对、对准、合拢分别拍摄，合拢前不得先发兵。"


def contact(text):
    """人物反打不能承担道具操作，冲突时退回编剧，禁止删除动作。"""
    return re.search(
        r"(?<!对)手|指尖|递|交付|交给|抓|拿|捧|匣|盒|剑|令牌|抚摸|握|转身离|迈步|入画|"
        r"摸|触碰|拾起|取出|放下|举起|托起|拔出|推动|移交|拼合|按住|合验|验合|合拢两半|合上虎符",
        text,
    )


def make_act(a, tr, info, slots, facts, history):
    from .story import request, text

    names = list(tr["cast"])
    order = []
    turn = sum(bool(z["actor"]) for z in history)
    for k, step in slots:
        if step:
            order.append([k, "旁白" if step == "reveal" else "画外", STEPS[step][1]])
        else:
            order.append([k, names[turn % 2], "演员单人上半身，" + tr["cast"][names[turn % 2]]["identity"]])
            turn += 1

    def parse(out):
        if len(out.get("shots", [])) != len(order):
            raise ValueError("严格按镜号给每镜一项")
        seq = []
        for z, (i, role, act), (_, step) in zip(out["shots"], order, slots):
            say = text(z.get("say"), 80).strip("“”")
            said = text(z.get("who")).split("（")[0].split("(")[0].strip()
            if not step and said != role:
                raise ValueError(
                    f"第{i}镜应由{role}说话，不得把另一人的台词套给该角色，请按说话人的身份重写整幕。"
                )
            clean = lambda v: re.sub("[^一-鿿]", "", v)
            if any(clean(say) == clean(old["lines"][0]["text"]) for old in history + seq):
                raise ValueError(f"第{i}镜复述已有台词。让情节推进。")
            fact_guard(say, f"第{i}镜对白")
            if not 5 <= len(re.findall("[一-鿿]", say)) <= 24:
                raise ValueError("每镜均说五至二十四字")
            if not text(z.get("tone")) or not text(z.get("emotion")):
                raise ValueError("每镜均要语气和情绪")
            if step:
                label, move, fid = STEPS[step]
                speaker = (
                    "旁白"
                    if step == "reveal"
                    else text(z.get("who")).replace("（画外）", "").replace("画外音", "").strip("（）() ·")
                )
                if speaker not in names and step != "reveal":
                    raise ValueError("画外对白填写两位人物中的一人姓名")
                if step == "reveal" and ("阳陵虎符" not in say or "合" not in say or "调兵" not in say):
                    raise ValueError("收尾直说阳陵虎符与验合调兵")
                beats = [move.split("，")[0], move, "保持原图比例，焦点稳定"]
                seq.append(
                    dict(
                        visual="plate",
                        plate=step,
                        label=label,
                        motif="国博馆藏摄影",
                        actor="",
                        camera="实物图微距 · " + label,
                        frame=move,
                        action=move,
                        beats=beats,
                        emotion=z["emotion"],
                        seconds=7.4,
                        sound="金属轻擦" if step != "meet" else "铜声合拢",
                        kind="史实" if speaker == "旁白" else "演绎",
                        evidence=list(facts) if speaker == "旁白" else [fid],
                        lines=[dict(speaker=speaker, text=say, tone=z["tone"])],
                    )
                )
                continue
            beats = [text(z.get(k), 56) for k in ["eyes", "move", "end"]]
            if not all(len(b) >= 2 for b in beats):
                raise ValueError(f"第{i}镜须逐项写明眼神、头肩动作和收尾表情。")
            conflict = contact("。".join(beats))
            if conflict:
                raise ValueError(
                    f"第{i}镜表演出现「{conflict.group()}」，人物只写眼神、表情和头肩动作。验合保留在指定实物镜头。"
                )
            frame = "木构值房内，侧窗日光，单人半身反打，头肩清楚，背景是虚化木墙，不展示道具"
            seq.append(
                dict(
                    visual="h3",
                    actor=role,
                    kind="演绎",
                    frame=frame,
                    motif="木构值房内",
                    label=text(z.get("label"), 16) or role,
                    camera="稳定单人胸像反打",
                    beats=beats,
                    action="。".join(beats),
                    emotion=z["emotion"],
                    sound="远处风声，衣料轻擦",
                    evidence=[],
                    seconds=max(6.5, min(9, 3 + len(say) * 0.25)),
                    lines=[dict(speaker=role, text=say, tone=z["tone"])],
                )
            )
        if len({s["lines"][0]["text"] for s in seq}) != len(seq):
            raise ValueError("不要重复台词")
        return seq

    spec = """你是编剧兼演员指导。按给出的顺序和说话人原创当前幕，演员镜号不可换人，‘画外’选二人之一接话。每镜一道话五到二十四字，语气和情绪必填。用具体口语，角色有过去和牵挂，潜台词比科普重要。角色戏只演一个清晰且自然的头肩动作（微偏头、倾身或垂眸等），写出眼神和变化，不能写手势、拿东西或出现任何道具，人物构图内不准出现虎符。虎符全部动作已安排专门的实物镜头，须写同场的画外对白串联。禁止断痕、金丝走向、密令暗号、兵数等虚构考据。末幕最后一镜旁白必须说阳陵虎符和验合调兵。按本幕顺序逐个输出 {"shots":[{"who":"演员姓名或旁白","label":"短镜名","say":"台词","tone":"音色停顿重音变化","emotion":"感受变化","eyes":"眼神","move":"单一可观察的头肩运动","end":"收尾表情"}]}。"""
    spec += "严格遵守本幕顺序，who 只填姓名，绝不填‘画外’。凡非第四幕最后一镜均不能写旁白。每句尽量十至十六字，口语有节奏。写真实的互相接话，不要复述前幕。先看人物身份，不能把求发兵和守规矩的角色颠倒。"
    spec += "人物镜的眼神、动作、表情字段只写身体运动和视线方向。每镜仅一个可见头肩动作，简洁交代起止与对应情绪，不叠加多次转头或反复移动视线。画外物件的名称仅可用于对白，不能写入上述表演字段。"
    return request(
        a, "本幕编剧与表演导演", spec, dict(info, 本幕顺序=order), min(5500, len(order) * 435 + 400), parse
    )


def lock(s):
    base=identity(
        *[
            s.get(k)
            for k in (
                "actor",
                "visual",
                "plate",
                "motif",
                "camera",
                "frame",
                "beats",
                "action",
                "evidence",
                "frames",
            )
        ]
    )
    if s.get("blocking_version")==3:
        return identity(base,3,s.get("coverage"),s.get("axis"),s.get("key_action"),
                        [(x["speaker"],x["text"]) for x in s.get("lines",[])])
    return base


def attest(plan):
    body = plan["shots"][:-1]
    if plan.get("artifact_ref"):
        validate()
        actual = {s["index"]: s["plate"] for s in body if s.get("plate")}
        if actual != layout(len(body)) or plan["artifact_ref"]["sha256"] != SHA:
            raise Blocked("验合镜头不完整或原件参考已变化。")
        for s in body:
            if s.get("plate"):
                if s["actor"] or s["visual"] != "plate" or s["action"] != STEPS[s["plate"]][1]:
                    raise Blocked("实物动作不能替换为演员表演。")
            elif not s["actor"]:
                raise Blocked("未绑定文物的空镜不可生成替代品。")
    if plan.get("version",1)>=3 and any(s.get("blocking_version")!=3 for s in body):
        raise Blocked("镜头缺少已核准的机位及对白记录。")
    if plan.get("version", 1) >= 2 and any(not s.get("lock") or lock(s) != s["lock"] for s in body):
        raise Blocked("已核准的镜头内容发生变化，不能继续。")
