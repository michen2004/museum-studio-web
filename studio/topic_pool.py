"""策展题按实际命题和原文定位绑定。外部题目、画像不能写回馆藏事实。"""

import hashlib
import json

from .corroborate import grade
from .knowledge import KB, normalize
from .settings import ROOT, load


def signature(question, ids, facts):
    raw = [
        question,
        [
            [
                i,
                facts[i].get("kind"),
                facts[i].get("source"),
                facts[i]["claim"],
                facts[i].get("excerpt")
                or facts[i].get("quote")
                or facts[i].get("note"),
            ]
            for i in ids
        ],
    ]
    return hashlib.sha256(json.dumps(raw, ensure_ascii=False).encode()).hexdigest()


def eligible(pack):
    cross = pack.get("knowledge", {}).get("admission", {}).get("cross", {})
    held = {row.get("id") for row in pack.get("held", [])}
    return {
        f["id"]: f
        for f in pack["approved"]
        if f["id"] not in held and grade(cross.get(f["id"], [])) != "冲突"
    }


def curated(facts):
    extra = ROOT / "data/topics_extra.json"
    for refs, level, q in [
        *[(ids, 1, q) for ids, q in KB["topics"]],
        *(load(extra) if extra.exists() else []),
    ]:
        ids = refs.split()
        if ids and set(ids) <= facts.keys():
            key = signature(q, ids, facts)
            yield {
                "topic_id": key[:16],
                "signature": key,
                "question": q,
                "evidence": ids,
                "depth": level,
                "source": "策展题",
            }


def review(items, facts, title, limits, agent):
    """第二次独立核证。每个分问都要有非空依据，重复、无结论、跨题引用均不放行。"""
    out = agent.ask(
        "推荐题核验员",
        "独立验证每个问题。每题只许使用该题的编号。拆出全部必答项，核对前提、每一关系、数值、因果、"
        "时代与对象，不能借用其他题的材料。题目要求的任一项或暗含前提不成立就退回，指出缺哪条。"
        "一条主来源能直接回答即可，另一机构未覆盖不等于反证。禁止用类比或对照材料证明本体。"
        "解释观察与设计的开放问题可以通过，须有可见依据。通过题按1至4个子问题标注最小充分的编号，"
        "每个引用都要用到。只输出 JSON，checks 每个题号恰好一行。"
        '{"checks":[{"n":1,"ok":true,"parts":[{"ask":"简短分问","ids":["编号"]}],"why":"具体支持点或缺口"}]}',
        {
            "对象": title,
            "限制": limits,
            "可核命题": {
                k: [
                    f["kind"],
                    f["claim"],
                    (f.get("excerpt") or f.get("quote") or f.get("note", ""))[:240],
                ]
                for k, f in facts.items()
            },
            "题目": [[n, t["question"], t["evidence"]] for n, t in enumerate(items, 1)],
        },
        max(1500, len(items) * 320),
    )
    checked = out.get("checks")
    if not isinstance(checked, list):
        checked = []
    result = {}
    for n, t in enumerate(items, 1):
        rows = [
            v
            for v in checked
            if isinstance(v, dict) and type(v.get("n")) is int and v["n"] == n
        ]
        row = rows[0] if len(rows) == 1 else {}
        reason = str(row.get("why") or "未获完整核验报告")[:150]
        parts = row.get("parts")
        valid = (
            row.get("ok") is True
            and isinstance(row.get("why"), str)
            and row["why"].strip()
            and isinstance(parts, list)
            and 1 <= len(parts) <= 4
            and all(
                isinstance(p, dict)
                and isinstance(p.get("ask"), str)
                and 0 < len(p["ask"].strip()) <= 100
                and isinstance(p.get("ids"), list)
                and p["ids"]
                and all(isinstance(i, str) and i in t["evidence"] for i in p["ids"])
                for p in parts
            )
            and {i for p in parts for i in p["ids"]} == set(t["evidence"])
        )
        result[t["signature"]] = {
            "ok": bool(valid),
            "reason": reason
            if valid or row.get("ok") is not True
            else "分问与依据编号不一致",
            "required": [{"ask": p["ask"], "ids": p["ids"]} for p in parts]
            if valid
            else [],
        }
    return result


def expand(pack, facts, agent):
    """新对象无预设题时，从同一份已审核材料提出问题，再独立拆问核验。"""
    data = agent.ask(
        "候选选题编辑",
        "面向同一件文物提出4到8道问题。覆盖直观细节、关系或原理、历史情境等不同层次，"
        "从可见线索出发，先有回答的证据再提问，避免题面重复或泄露答案。每题绑定1到5条必要编号，"
        "不引入题外地点、人物、目的或因果。level 为0入门、1进阶、2专业。"
        '输出 {"items":[{"question":"具体问句？","ids":["编号"],"level":1}]}',
        {
            "对象": pack["title"],
            "边界": pack["limits"],
            "证据": {i: [f["kind"], f["claim"]] for i, f in facts.items()},
        },
        1600,
    )
    seen = set()
    rows = data.get("items")
    for row in rows[:8] if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        q, ids, level = row.get("question"), row.get("ids"), row.get("level")
        if (
            isinstance(q, str)
            and 6 <= len(q) <= 84
            and q.endswith(("？", "?"))
            and normalize(q) not in seen
            and isinstance(ids, list)
            and 1 <= len(ids) <= 5
            and all(isinstance(i, str) and i in facts for i in ids)
            and len(set(ids)) == len(ids)
            and type(level) is int
            and level in (0, 1, 2)
        ):
            seen.add(normalize(q))
            key = signature(q, ids, facts)
            yield {
                "topic_id": key[:16],
                "signature": key,
                "question": q,
                "evidence": ids,
                "depth": level,
                "source": "核准材料扩题",
            }
