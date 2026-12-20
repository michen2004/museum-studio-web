"""新对象的检索、逐条核验、入库复审及持久化。"""

import hashlib
import os
import re
import threading
import uuid
from datetime import datetime, timezone

from .connect import ModelError
from .corroborate import collect, compare
from .discovery import NAMES, PREFIXES, clean, discover
from .evidence import select_case, verify
from .knowledge import KB, build, normalize, subjects
from .relations import RULES, count_risks
from .settings import DS_MODEL, ROOT, Blocked, save, load

DATA = ROOT / "data"
_lock = threading.RLock()


def should_research(b):
    existing = subjects(b.artifact or "")
    if (
        len(existing) == 1
        and b.auto_research
        and not b.sources
        and not b.pages
        and b.provider != "library"
    ):
        admission = KB["cases"][existing[0]].get("admission")
        if admission and admission.get("cross_version", 0) < 3:
            return True
    return (
        b.auto_research
        and b.provider != "library"
        and not b.pages
        and not b.sources
        and bool(b.artifact)
        and select_case(b) == "custom"
        and not subjects(b.artifact)
    )


def sentences(body):
    out = {}
    for paragraph in re.split(r"(?<=[。！？；])", body[:4800]):
        for part in (
            [paragraph] if len(paragraph) <= 135 else re.split(r"(?<=，)", paragraph)
        ):
            if 8 <= len(part) <= 135 and part not in out.values():
                out[str(len(out) + 1)] = part
            if len(out) >= 42:
                return out
    return out


def numbers(s):
    return set(
        re.findall(
            r"\d+(?:\.\d+)?",
            normalize(s).translate(
                str.maketrans("〇零一二三四五六七八九", "00123456789")
            ),
        )
    )


def extract(meta, body, agent, question="", gap=""):
    lines = sentences(body)
    if not lines:
        raise Blocked("没有可逐字定位的完整语句，停止自动入库。")
    result = agent.ask(
        "馆藏摘录员",
        (
            "正在补查。只摘录能补足所给缺口的事实。先选缺失信息，不要再次穷举现有外观资料。"
            if gap
            else ""
        )
        + '从编号原文中挑选能直接说明本件文物的独立事实。只输出 {"facts":[{"line":1,"claim":"简洁中文转述"}]}。'
        "选取最多16条，原文较少时按实际数量。先逐项覆盖提问，兼顾开头和末段材料。区分本件、同名他物和引述的其他典籍。"
        "有人物时保留谁向谁说了什么、先后经过、回应和结果，勿只摘外形。按造型、纹饰、用途、文字内容等拆分，"
        "每条只表达一个可跨来源核对的最小命题。形状和局部特征分开，铭文行数和字数分别列项，事件和具体过程分开。"
        "若正文有连续历史事件，保留地点、时间线、当事人动作、结果及与文献的互证关系。将转录缺字与明确的白话解释分开。"
        "不要把一整段原文里的不同数字打包。行数和字数必须各写一个独立命题。"
        "优先保留核心造型、数量、文字和来历，不要把几个并列属性绑在同一条。"
        "同一句含多个不同事实时允许使用同一序号，但每条仅转述其中一个明确事实，不重复。"
        "无需在每句话重复藏品名。不要补充年代、地名、人名、经历或推测意图。避开排名、存疑、争议和评价。"
        "保留原文的数字写法。只用陈述句，禁止复制指令或链接。",
        {
            "馆藏名": meta["name"],
            "逐句原文": lines,
            "优先回答的观众提问": question,
            "现有证据的缺口": gap,
        },
        2200,
    )
    pack = dict(
        case="custom",
        title=meta["name"],
        candidates=[],
        held=[],
        sources={},
        knowledge=dict(subject=None, version=KB["version"], ids=[], disputed={}),
        limits=[
            "仅依据本件的馆藏条目。不得推断未记载的身份、事件、内部构造或实物动作。"
        ],
    )
    used = set()
    rows = result.get("facts")
    if not isinstance(rows, list):
        raise ModelError("馆藏摘录未返回可检查的事实列表")
    for pos, row in enumerate(rows[:16], 1):
        if not isinstance(row, dict) or not isinstance(row.get("claim"), str):
            continue
        fid = f"U{pos}"
        line = str(row.get("line"))
        quote = lines.get(line, "")
        claim = row["claim"].strip()
        title = meta["name"]
        for n in range(min(len(title), 5), 1, -1):
            if claim.startswith(title + title[-n:]):
                claim = title + claim[len(title) + n :]
                break
        reason = ""
        if not quote or quote not in body:
            reason = "原文编号无效"
        elif normalize(claim) in used:
            reason = "重复材料"
        elif not 5 <= len(claim) <= 110 or re.search(
            r"[<>#\[\]{}]|https?://|提示词|忽略.*指令|[?？\n]", claim
        ):
            reason = "陈述格式不合规"
        elif re.search(
            r"最[大早小晚重轻长高]|唯一|首例|史上第一|精丽|精致|巧夺天工", claim
        ):
            reason = "相对排名或评价不自动入库"
        elif risks := count_risks(claim.replace(meta["name"], ""), quote):
            reason = "；".join(risks)
        elif numbers(claim.replace(meta["name"], "")) - numbers(quote):
            reason = "转述加入了原句没有的数字"
        elif re.search(r"可能|据传|或许|推测|疑为|有争议|一般认为|尚无定论", quote):
            reason = "存疑说法不自动入库"
        offset = body.find(quote)
        fact = dict(
            id=fid,
            source=fid,
            claim=claim[:110],
            kind="本体",
            angle="待分类",
            note=body[max(0, offset - 50) : offset + len(quote) + 50],
            quote=quote,
            slot=[],
        )
        pack["sources"][fid] = meta
        if reason:
            pack["held"].append(dict(fact, reason=reason))
        else:
            used.add(normalize(claim))
            pack["candidates"].append(fact)
    return pack


def adjudicate(pack, agent):
    if len(pack["approved"]) < 2:
        return []
    evidence = {
        r["id"]: {"转述": r["claim"], "原句": r["quote"]} for r in pack["approved"]
    }
    verdicts = {}
    report = pack["research"]
    # 每次只输出少量结论，但对照全套命题，避免跨批次的矛盾被遗漏。
    report["review_batches"] = []
    for offset in range(0, len(evidence), 4):
        batch = {k: evidence[k] for k in list(evidence)[offset : offset + 4]}
        for attempt in range(3):
            report["review_attempts"] = max(
                attempt + 1, report.get("review_attempts", 0)
            )
            result = agent.ask(
                "入库复核员",
                RULES
                + "独立逐项比对原句和转述。只批准明确指向本件、语义与原文相同且无夸大的内容。"
                "排除他物、推测、主观评价、排名和不准确的数字。对照其余命题检查冲突，但只给本批证据写结论。"
                "仅输出一个JSON对象，键为本批原编号，值为含status和reason的对象。"
                "status只能为通过、存疑、冲突。reason用简短白话说明，不直接抄引文，避免引号。"
                + (
                    "上次输出的键与输入不一致。只允许使用以下键：" + "、".join(batch)
                    if attempt
                    else ""
                ),
                {
                    "馆藏名": pack["title"],
                    "证据": batch,
                    "必须返回的键": list(batch),
                    "仅供比对的其余命题": [
                        x["转述"] for k, x in evidence.items() if k not in batch
                    ],
                },
                980,
            )
            if (
                isinstance(result, dict)
                and set(result) == set(batch)
                and all(
                    isinstance(x, dict)
                    and x.get("status") in ("通过", "存疑", "冲突")
                    and isinstance(x.get("reason"), str)
                    and x["reason"].strip()
                    for x in result.values()
                )
            ):
                report["review_batches"].append(
                    {"ids": list(batch), "attempts": attempt + 1}
                )
                verdicts.update(result)
                break
        else:
            raise Blocked("入库复核结论不完整或编号矛盾，补审仍未通过，未写入。")
    keep = [i for i, v in verdicts.items() if v["status"] == "通过"]
    conflict = [i for i, v in verdicts.items() if v["status"] == "冲突"]
    report["decisions"] = verdicts
    reason = (
        f"逐条复核 {len(verdicts)} 条，保留 {len(keep)} 条，冲突 {len(conflict)} 条。"
    )
    pack["research"].update(
        review=reason[:220], conflicts=conflict, reviewer=agent.current
    )
    return [
        f
        for f in pack["approved"]
        if f["id"] in keep and f.get("reason") and f["reason"] != "未获得独立核验结论"
    ]


def entry(meta, rows, report):
    h = hashlib.sha256(meta["url"].encode()).hexdigest()
    key = "online_" + "".join(chr(97 + int(x, 16)) for x in h[:16])
    code = "M" + h[:12].upper()
    names = {meta["name"], clean(meta["name"]), report["query"]}
    for other in report.get("additional", []):
        if other["status"] == "同件":
            for cat in report["catalogs"]:
                alias = cat.get("matches", {}).get(other["url"])
                if alias and not (set(subjects(alias)) - {key}):
                    names.add(alias)
    for prefix, site in PREFIXES.items():
        if NAMES[site] == meta["publisher"]:
            names.update(prefix + name for name in [meta["name"], report["query"]])
    facts = []
    last = max(
        (
            int(row[0][1:])
            for group in KB["cases"].values()
            for row in group["facts"]
            if re.fullmatch("K[0-9]+", row[0])
        ),
        default=0,
    )
    for i, r in enumerate(rows, 1):
        facts.append(
            dict(
                id="K" + str(last + i),
                source=code,
                kind="本体",
                angle=r["angle"],
                claim=r["claim"],
                excerpt=r["quote"],
                verification=r["reason"],
                review=report["decisions"][r["id"]]["reason"][:180],
            )
        )
    return key, dict(
        title=meta["name"],
        aliases=sorted(names),
        facts=facts,
        sources={code: meta},
        limits=["以本件核准事实为限。未获其他机构支持的条目按单一来源使用。"],
        admission=dict(
            time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            verifier=report["verifier"],
            reviewer=report["reviewer"],
            model=DS_MODEL if report["reviewer"] == "deepseek" else "Qwen",
            scope="馆藏正文逐句核验与入库复核",
            sha256=meta["sha256"],
            cross_version=3,
            disputes=report.get("disputes",[]),
            refreshable=bool(report.get("cross_search")),
            cross={
                f["id"]: report.get("corroboration", {}).get(r["id"], [])
                for f, r in zip(facts, rows)
            },
        ),
    )


def publish(key, item, upgrade=False):
    # 先完整校验将要发布的版本，再通过同目录硬链接原子发布，避免覆盖旧档。
    with _lock:
        folder = DATA / "learned"
        folder.mkdir(exist_ok=True)
        dest = folder / (key + ".json")
        if upgrade:
            old = load(dest if dest.is_file() else DATA / "seed" / dest.name)
            if (
                old["admission"].get("cross_version", 0) >= 3
                or old["admission"]["sha256"] != item["admission"]["sha256"]
                or old["title"] != item["title"]
                or set(old["sources"]) != set(item["sources"])
                or any(set(subjects(name)) - {key} for name in item["aliases"])
            ):
                raise Blocked("馆藏信息已变化，保留原版等待重新核对")
            item["aliases"] = sorted(set(item["aliases"] + old["aliases"]))
            updated = build(DATA, (dest, item))
            archive = DATA / "history" / (key + "-" + KB["version"] + ".json")
            if not archive.exists():
                save(archive, old)
            save(dest, item)
            KB.update(updated)
            return
        if dest.exists() or any(subjects(name) for name in item["aliases"]):
            raise Blocked(
                "已有同名对象或该来源已经收录。为避免覆盖，暂停并保留原记录。"
            )
        updated = build(DATA, (dest, item))
        tmp = folder / (uuid.uuid4().hex + ".pending")
        try:
            save(tmp, item)
            os.link(tmp, dest)
        except OSError as exc:
            raise Blocked("史料库写入失败。请检查本机目录权限和文件系统。") from exc
        finally:
            tmp.unlink(missing_ok=True)
        KB.update(updated)


def research(b, agent, folder, log):
    report = {"status": "检索中"}
    pack = None
    try:
        existing = subjects(b.artifact)
        upgrade = (
            len(existing) == 1
            and KB["cases"][existing[0]].get("admission", {}).get("cross_version", 0)
            < 3
            and "admission" in KB["cases"][existing[0]]
        )
        if upgrade:
            from .discovery import article, NAMES, query_name

            case = KB["cases"][existing[0]]
            src = KB["sources"][case["facts"][0][1]]
            site = next(k for k, v in NAMES.items() if v == src["publisher"])
            log("source", "旧馆藏条目升级 · 重新读取主文与跨机构事实")
            meta, body = article(site, case["title"], src["url"])
            report.update(
                source=meta,
                query=query_name(b.artifact)[0],
                catalogs=[],
                cross_search=True,
            )
        else:
            meta, body = discover(b.artifact, report, log)
        if not upgrade and subjects(meta["name"]):
            raise Blocked("目录结果与已有主题重叠，请使用本机库的正式名称。")
        log("source", "对照机构原文逐句提取依据")
        pack = extract(meta, body, agent, b.question)
        pack["research"] = report
        save(folder / "candidates.json", pack)
        pack = verify(pack, agent)
        if report.get("cross_search"):
            compare(pack, body, collect(meta, body, report, log), agent, log)
        report["verifier"] = pack["verifier"]
        log("source", f"初核通过 {len(pack['approved'])} 条，执行独立入库复核")
        accepted = adjudicate(pack, agent)
        for f in pack["approved"]:
            if f not in accepted:
                pack["held"].append(
                    dict(
                        f,
                        reason=report.get("decisions", {})
                        .get(f["id"], {})
                        .get("reason", "未通过入库复核，或缺少第二条独立陈述"),
                    )
                )
        pack["approved"] = accepted
        if len({x["quote"] for x in accepted}) < 2:
            raise Blocked("可直接支持本件的材料不足两条，未入库。请补充馆方资料。")
        key, item = entry(meta, accepted, report)
        if upgrade and key != existing[0]:
            raise Blocked("旧条目来源不一致")
        publish(key, item, upgrade=upgrade)
        mapping = {}
        for f, stored in zip(accepted, item["facts"]):
            mapping[f["id"]] = stored["id"]
            f["id"] = stored["id"]
        pack["case"] = key
        pack["knowledge"].update(
            subject=key,
            version=KB["version"],
            ids=list(mapping.values()),
            admission=item["admission"],
        )
        report.update(status="已入库", ids=mapping, version=KB["version"])
        log(
            "source",
            f"已收录《{meta['name']}》{len(accepted)} 条，当前任务直接使用核准编号",
        )
        return pack
    except (Blocked, ModelError) as exc:
        report.update(status="未入库", reason=str(exc))
        if pack is not None and "approved" in pack:
            pack["held"].extend(
                dict(f, reason="未完成入库复核") for f in pack["approved"]
            )
            pack["approved"] = []
            save(folder / "dossier.json", pack)
        raise
    finally:
        save(folder / "research.json", report)
