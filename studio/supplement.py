"""找不到问题的答案时重新查证。补充材料单独归档，不覆盖共享条目。"""

from copy import deepcopy
from .settings import Blocked, save
from .discovery import NAMES, article, query_name
from .research import extract, verify, collect, compare, adjudicate


def fill(b, pack, agent, folder, log):
    gap = pack["scope"]["reason"]
    log("source", "题目缺证，按缺口回读机构正文并重新交叉核对")
    info = deepcopy(pack["knowledge"]["admission"])
    pack["knowledge"]["admission"] = info
    src = next((x for x in pack["sources"].values() if x.get("sha256") == info["sha256"]), None)
    if not src:
        raise Blocked("无法定位原机构材料")
    site = next(k for k, v in NAMES.items() if v == src["publisher"])
    meta, body = article(site, pack["title"], src["url"])
    if meta["sha256"] != info["sha256"]:
        raise Blocked("馆藏正文已变化，需要重建依据")
    report = dict(query=query_name(b.artifact)[0], catalogs=[], source=meta, status="补充核验中", gap=gap)
    new = extract(
        meta,
        body,
        agent,
        b.question,
        "只补充能够直接回答以下缺口的事实，优先提取原文明确的事件、人物和行为。" + gap,
    )
    new["research"] = report
    save(folder / "supplement-candidates.json", new)
    verify(new, agent)
    compare(new, body, collect(meta, body, report, log), agent, log)
    accepted = adjudicate(new, agent)
    used = {x["claim"] for x in pack["approved"]}
    mapping = {}
    for item in accepted:
        if item["claim"] in used:
            continue
        old = item["id"]
        fid = "S" + old[1:]
        mapping[old] = fid
        if any(x["id"] == fid for x in pack["approved"]):
            raise Blocked("补充编号重复")
        row = dict(item, id=fid, source=fid)
        pack["sources"][fid] = meta
        pack["approved"].append(row)
        info.setdefault("cross", {})[fid] = report["corroboration"].get(old, [])
    report.update(status="任务补证", ids=mapping)
    pack["supplement"] = report
    pack["limits"].append("S 编号来自二次检索，仅用于本任务。完整支持和部分支持按每条核验记录分别标注。")
    save(folder / "supplement.json", report)
    if not mapping:
        raise Blocked("按问题补查后仍无新增依据，停止写作")
    log("source", f"新增 {len(mapping)} 条任务依据，再核对原问题")
