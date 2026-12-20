"""将成稿的史审结论展示给观众。引文和审核意见仅在原话及编号未改变时随镜展示。"""

import hashlib
import json


def transcript_key(shots):
    rows = [
        [
            [[line.get("speaker", "旁白"), line["text"]] for line in s["lines"]],
            s["evidence"],
        ]
        for s in shots
    ]
    return hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def attach(rows, plan):
    audits = plan.get("review", {}).get("relations") or []
    if not audits or not isinstance(audits[-1], list):
        return
    final = {
        r["index"]: r
        for r in audits[-1]
        if isinstance(r, dict) and type(r.get("index")) is int
    }
    for r in rows:
        decision = final.get(r["index"], {})
        if r["kind"] != "演绎" or not r["actor"] or not r["lines"]:
            continue
        r["boundary"] = "人物对白、神态、动作和场景均为演绎。"
        if not r["evidence"]:
            r["boundary"] = "本镜表现人物当下的心情与选择，未引用史料。"
            continue
        anchors = {x["id"]: x["claim"] for x in r["sources"]}
        if (
            decision.get("status") == "通过"
            and decision.get("evidence") in anchors
            and anchors[decision["evidence"]] == decision.get("anchor")
            and " ".join(t["text"] for t in r["lines"]) == decision.get("line")
            and decision.get("frame") == r["frame"]
            and decision.get("action") == r["action"]
            and isinstance(decision.get("reason"), str)
        ):
            r["boundary"] = "史料与演绎分开看　" + decision["reason"][:245]
        else:
            r["boundary"] += "所引资料只支持下方的核准事实。"


def confirmed(item, shots):
    ids = item["shots"]
    support = item.get("supporting_quotes", [])
    if not isinstance(support, list):
        return False
    direct = item.get("direct_shots", ids)
    if (
        not isinstance(direct, list)
        or not direct
        or not all(type(i) is int and i in ids for i in direct)
    ):
        return False
    verified = {
        k for i in direct if shots[i - 1]["lines"] for k in shots[i - 1]["evidence"]
    }
    cited = set(direct)
    for note in support:
        if not isinstance(note, dict):
            return False
        k, i, q, why = [note.get(x) for x in ("id", "shot", "quote", "why")]
        if (
            type(i) is not int
            or i not in ids
            or not isinstance(q, str)
            or len(q.strip()) < 4
            or not isinstance(why, str)
            or not why.strip()
            or k not in shots[i - 1]["evidence"]
            or q not in " ".join(l["text"] for l in shots[i - 1]["lines"])
        ):
            return False
        verified.add(k)
        cited.add(i)
    return (
        set(ids) == cited
        and verified
        and isinstance(item["evidence"], list)
        and set(item["evidence"]) == verified
    )
