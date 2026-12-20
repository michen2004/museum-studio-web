"""核对旁白承诺的视角。图版上的设问与揭晓分时处理。"""

import re

_CHANGE = re.compile(
    r"(?:再|接着|一同|一起)?(?:转到|来到|绕到|走到|切到|切至|转至|换到|移到|换|绕至)"
    r"(?:这件器物的|物件的|它的|器物的|另一张|另一|别的|一个|一张|个|张|到|另外一|另一个){0,2}"
    r"(?P<view>正面|背面|另一面|侧面|斜侧|底面|俯视|仰视|视角|角度)(?:照|图)?"
    r"|(?:翻过来|转过身去|翻到背后|翻转器物|把它转过来)(?:看|瞧|，)"
    r"|角度一变|换(?:一)?个方向(?:打量|观察|端详|看)"
)
_FIGURE = re.compile(
    r"^[，, ]?(?:重新)?(?:想|思考|理解|体会|说|解释|考虑|读|提问|判断|讨论|审视这段历史)"
)
_EXCEPT = re.compile(
    r"(?:没有|没法|无法|不能|不用|不必|无须|难以|无需|不需要|不妨想象|假设|假如|如果|倘若|假使)(?:再|去|我们)?$"
)
_ALIAS = {"斜侧": {"侧面", "斜侧"}, "侧面": {"侧面", "斜侧"}}


def check(lines, gallery):
    if not gallery:
        return []
    photos = {
        r["id"]: r.get("view", "")
        for r in gallery
        if isinstance(r, dict) and r.get("kind") == "实物摄影" and r.get("id")
    }
    views = set(photos.values()) - {"", "局部", "未知"}
    flags = []
    for i, line in enumerate(lines, 1):
        for m in _CHANGE.finditer(line):
            view = m["view"] or ("角度" if re.search("角度|方向", m[0]) else "背面")
            if _EXCEPT.search(line[: m.start()]) or (
                view in {"角度", "视角", "侧面"} and _FIGURE.match(line[m.end() :])
            ):
                continue
            available = _ALIAS.get(view, {view})
            if len(views) >= 2 and (
                view in {"角度", "视角", "另一面"} or views & available
            ):
                continue
            flags.append(
                {
                    "item": "实物视角",
                    "index": i,
                    "status": "退回",
                    "quote": line,
                    "span": m[0],
                    "reason": "核准实物视角为"
                    + ("、".join(sorted(views)) or "未明")
                    + "。无法兑现“"
                    + m[0]
                    + "”。只沿可见轮廓移动目光，或放大已有细节。保留当镜观察对象，不能当作转到了新的一面。",
                }
            )
            break
    return flags


def remove_standalone_cues(lines, gallery):
    """只去掉位于两处标点之间的独立转面口令。保留名词、事实、限定和相邻分句。"""
    out = list(lines)
    edits = []
    for item in check(lines, gallery):
        i = item["index"] - 1
        span = item["span"]
        if not re.fullmatch(r"(?:再|接着)?换(?:个|一个|到另一个)?(?:角度|视角|侧面)", span):
            continue
        match = re.search(r"(?<=[，；。])" + re.escape(span) + "，", lines[i])
        if not match or lines[i].count(span)!=1:
            continue
        shorter = lines[i][:match.start()]+lines[i][match.end():]
        if len(shorter)<12 or check([shorter],gallery):
            continue
        out[i] = shorter
        edits.append({"index":i+1,"before":lines[i],"after":shorter,"removed":span})
    return out, edits


def opening(match, shot, plan, photos):
    """先让观众看轮廓，避免把稍后才说的答案整条印在开场。保留全部后台证据。"""
    if shot.get("index") != 1 or match.get("layout") not in {"史料对读", "图文互证"}:
        return match
    line = "".join(row["text"] for row in shot.get("lines", [])).strip()
    if not line.endswith(("？", "?")) or not re.search(
        "为什么|什么|哪|怎么|如何|谁|何以|凭|哪里|几|有没有|能否|为何|是不是", line
    ):
        return match
    fid = match.get("fact")
    required = plan.get("direction", {}).get("required", [])
    if not fid or not any(fid in q.get("ids", []) for q in required):
        return match
    if not any(fid in s.get("evidence", []) for s in plan["shots"][1:]):
        return match
    if (
        match.get("image") not in photos
        or match.get("type") in {"铭文", "史事"}
        or match.get("other")
    ):
        return match
    if re.search("回答是|答案是|原来是|就是|所以", line):
        return match
    return {
        **match,
        "layout": "藏品全貌",
        "claim": "",
        "fact": "",
        "deferred_fact": fid,
    }
