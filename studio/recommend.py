"""推荐计算不依赖用户点击历史。复核通过的同件命题是硬约束，偏好只参与排名。"""

import re
from collections import Counter
from hashlib import sha256
from time import perf_counter

import numpy as np

from .encoder import encode, encoder_status
from .knowledge import ANGLES, KB, normalize
from .settings import ROOT, load
from .topic_pool import curated, eligible, expand, review

CONFIG = load(ROOT / "data/recommend_config.json")
WEIGHTS = CONFIG["weights"]
SEMANTIC = CONFIG["mmr"]["semantic"]
RELEVANCE = CONFIG["mmr"]["relevance"]
LEVELS = ("入门", "进阶", "专业")
TRAITS = (
    (
        "历史沿革",
        r"考古|历史|出土|朝代|史学|铭文|文献|家书|年代|古汉语|古文字|生平|战争|史料",
        "历史事件、铭文记载、年代与出土经过",
    ),
    (
        "艺术表现",
        r"美术|审美|艺术|绘画|色彩|构图|纹[饰样]|造型|雕塑|摄影|设计|装饰|图案|平面",
        "形态轮廓、色彩纹饰、雕饰与构图",
    ),
    (
        "工艺技术",
        r"计算机|软件|编程|理工|工程|结构|建筑|技术|数学|力学|物理|机械|科学|算法|几何|原理|工艺|铸造|制作方法",
        "结构和功能怎样配合、工艺原理与空间关系",
    ),
    (
        "民俗文化",
        r"民俗|礼仪|礼器|表演|说唱|民间|习俗|生活|风俗|祭祀|俳优|亲情",
        "人物日常、民俗表演和礼仪",
    ),
    (
        "当代价值",
        r"收藏|保护|陈列|文保|修复|入藏|展陈|策展|纪念|现代价值",
        "保护、收藏经历与展出意义",
    ),
)


def _without_subject(text, subject):
    """把说明当前对象的短语从画像中拿掉，保留“喜欢家书”“关注说唱”等独立表达。"""
    if len(subject) < 2:
        return text
    title = re.escape(subject)
    introduction = (
        r"(?:(?:我|我们)?(?:这次|此次|这回|本次|在展厅|刚才|今天|正在|现在)?"
        r"(?:看(?:到|见|过)?|遇到|参观|讲解|面对|欣赏|路过|说|拍|讲|介绍|研究|观察|谈(?:到)?)"
        r"(?:的是|的是这件|的是这个|的是这尊|一件|这件|这个|这尊|一下)?|关于|至于|展品是|文物是|对象是)"
    )
    return re.sub(
        introduction + r"\s*[《「“]?" + title + r"[》」”]?(?:的?时候|时)?",
        "", text,
    ).strip(" 。、，,；;")


def taste(b, direction, *, subject=""):
    # 只把含义明确的信号转成类别。职业只在兴趣缺失时优先；明确避开的方向不算正偏好。
    p = b.profile

    def matches(t):
        return [k for k, pat, _ in TRAITS if re.search(pat, t)]

    negative = r"(?:不爱|不喜欢|不想看|不想听|不要|不看|不讲|讨厌|排除|不感兴趣)[^，。；,、\s]{1,9}"
    interests = _without_subject(p.interests, subject)
    avoid = set(matches(" ".join(re.findall(negative, interests))))
    cleaned = re.sub(negative, "", interests)
    direct = sorted(
        matches(cleaned),
        key=lambda a: next(
            re.search(pattern, cleaned).start() for k, pattern, _ in TRAITS if k == a
        ),
    )
    weak = matches(p.occupation)
    manual = b.angle if b.angle in ANGLES else None
    if manual:
        avoid.discard(manual)
    primary = [manual] if manual else []
    ordered = list(dict.fromkeys(primary + direct + weak))
    inferred = [direction.get("angle"), direction.get("secondary")]
    if not ordered and cleaned.strip() and not avoid:
        ordered = [k for k in inferred if k in ANGLES]
    ordered = [k for k in ordered if k not in avoid]
    affinity = {k: (0.0 if k in avoid else 0.25) for k in ANGLES}
    for i, key in enumerate(ordered):
        affinity[key] = 1 if i == 0 else 0.8 if i == 1 else 0.65
    tags = [s for k, _, s in TRAITS if k in ordered]
    # 名称能帮助编码器定位语境。只把它从属性标签里移除，避免破坏原有的语义信号。
    interests = re.sub(negative, "", p.interests).strip() if cleaned.strip() else ""
    interests = re.sub(
        r"\S+@\S+|\d{5,}|\d{1,3}\s*岁|(?:我叫|姓名[：:]?)[^，。、\s]+", "", interests
    )
    if p.nickname:
        interests = interests.replace(p.nickname, "")
    depth = (
        p.level
        if p.level in LEVELS
        else (direction.get("depth") if ordered or (p.age and p.age < 13) else None)
    )
    return {
        "angles": ordered,
        "explicit": [tag for tag in direct if tag not in avoid],
        "excluded": sorted(avoid),
        "affinity": affinity,
        "depth": depth if depth in LEVELS else None,
        "text": "；".join(([interests] if interests else []) + tags),
    }


def pool(pack, agent=None):
    facts = eligible(pack)
    path = ROOT / "data/topic_reviews.json"
    cert = load(path).get("checks", {}) if path.is_file() else {}
    items = list(curated(facts))
    if (
        not any(t["signature"] in cert for t in items)
        and agent
        and agent.current != "library"
        and facts
    ):
        # 完全新的同件材料：先提出题面、再分开审核。按当次任务存档，不写库。
        items = list(expand(pack, facts, agent))
        if items:
            cert = review(items, facts, pack["title"], pack.get("limits", []), agent)
    ok = []
    for t in items:
        row = cert.get(t["signature"], {})
        parts = row.get("required") or []
        if (
            row.get("ok") is not True
            or not parts
            or not all(
                isinstance(p, dict)
                and p.get("ask")
                and p.get("ids")
                and set(p["ids"]) <= set(t["evidence"])
                for p in parts
            )
            or {i for p in parts for i in p["ids"]} != set(t["evidence"])
        ):
            continue
        t.update(required=parts, reason=row["reason"])
        ok.append(t)
    return facts, ok


def mmr(items, sims, *, limit=3, beta=0.6, relevance=0.75):
    """每轮保留未舍入精度；只扣减已选题的最大重合，不改写第一题。"""
    if not 0 <= beta <= 1 or not 0 <= relevance <= 1:
        raise ValueError("重排参数应为 0 到 1")
    remaining = list(range(len(items)))
    picked = []
    reps = [0.0] * len(items)
    trace = []
    while remaining and len(picked) < limit:
        values = {
            i: (
                items[i]["score"]
                if not picked
                else relevance * items[i]["score"] - (1 - relevance) * reps[i]
            )
            for i in remaining
        }
        best = min(
            remaining,
            key=lambda i: (-values[i], -items[i]["score"], items[i]["topic_id"]),
        )
        trace.append({items[i]["topic_id"]: round(values[i], 6) for i in remaining})
        picked.append(best)
        remaining.remove(best)
        for i in remaining:
            a, b = set(items[i]["evidence"]), set(items[best]["evidence"])
            jaccard = len(a & b) / len(a | b)
            reps[i] = max(reps[i], beta * float(sims[i, best]) + (1 - beta) * jaccard)
    return [items[i] for i in picked], trace


def candidate_text(t, rows):
    return t["question"] + " " + "、".join(dict.fromkeys(f["angle"] for f in rows)) + " " + " ".join(f["claim"] for f in rows)


def score(
    items,
    facts,
    who,
    question="",
    *,
    encoder=None,
    weights=None,
    beta=SEMANTIC,
    relevance=RELEVANCE,
    votes=(),
):
    weights = WEIGHTS if weights is None else weights
    items = [dict(t) for t in items]
    if not items:
        return [], {
            "candidates": [],
            "status": "没有可用题目",
            "feedback": {},
            "mode": "none",
            "weights": {},
            "rounds": [],
        }
    corpus = []
    for t in items:
        rows = [facts[k] for k in t["evidence"]]
        topics = Counter(f["angle"] for f in rows)
        t["angles"] = {k: n / len(rows) for k, n in topics.items()}
        corpus.append(candidate_text(t, rows))
    flags = {"S": who["text"], "Q": question}
    encoded = {k: v for k, v in flags.items() if v and weights.get(k, 0) > 0}
    n = len(items)
    sims = np.zeros((n, n))
    mode = "rules"
    status = "无画像和问题，按策展顺序"
    if encoded or who["angles"] or who["depth"] or votes:
        try:
            mat = np.asarray(
                (encoder or encode)(
                    corpus + [i["question"] for i in items] + list(encoded.values())
                ),
                dtype=np.float32,
            )
            if (
                mat.ndim != 2
                or mat.shape[0] != 2 * n + len(encoded)
                or not np.isfinite(mat).all()
            ):
                raise ValueError("编码结果不完整")
            norms = np.linalg.norm(mat, axis=1, keepdims=True)
            if (norms < 1e-8).any():
                raise ValueError("零向量")
            vectors = mat / norms
            sims = (vectors[n : 2 * n] @ vectors[n : 2 * n].T).clip(0, 1)
            for r, key in enumerate(encoded):
                signals = (vectors[:n] @ vectors[2 * n + r]).clip(0, 1)
                for t, value in zip(items, signals):
                    t.setdefault("features", {})[key] = float(value)
            mode = "bge-m3"
            status = "本地 BGE-M3 · 语义与事实去重"
        except (ValueError, RuntimeError, ImportError, OSError, MemoryError) as exc:
            status = "编码不可用，全组改用视角、深度与事实去重 · " + type(exc).__name__
            for t in items:
                t.pop("features", None)
    for t in items:
        features = t.setdefault("features", {})
        if who["angles"] or who.get("excluded"):
            fraction = sum(
                w * who["affinity"].get(k, 0.25) for k, w in t["angles"].items()
            )
            # 单一偏好不以引用数量衡量：只要是回答本题必需的视角，便有直接贡献。
            if len(who["angles"]) == 1:
                direct = max(who["affinity"].get(k, 0.25) for k in t["angles"])
                mix = CONFIG["single_interest_bonus"]
                fraction = mix * direct + (1 - mix) * fraction
            features["A"] = fraction
        if who["depth"]:
            features["D"] = 1 - abs(LEVELS.index(who["depth"]) - t["depth"]) / 2
    active = {
        k: w
        for k, w in weights.items()
        if w > 0 and all(k in t["features"] for t in items)
    }
    norm = sum(active.values())
    active = {k: w / norm for k, w in active.items()}
    from .feedback import add_signal, blend
    feedback = add_signal(items, votes)
    active = blend(active, feedback)
    for t in items:
        t["score"] = sum(t["features"][k] * w for k, w in active.items())
        t["depth_label"] = LEVELS[t["depth"]]
    beta = beta if mode == "bge-m3" else 0.0
    if active:
        chosen, trace = mmr(items, sims, beta=beta, relevance=relevance)
    else:
        chosen, trace = items[:3], []
    return chosen, {
        "candidates": items,
        "mode": mode,
        "status": status,
        "weights": active,
        "feedback": feedback,
        "beta": beta,
        "relevance": relevance,
        "rounds": trace,
    }


def match_question(question, facts, items, *, encoder=None, subject=""):
    """找原问可能相关的命题。检索召回不能作为支持结论或代替原问。"""
    from .question_match import prioritize

    who = {"angles": [], "depth": None, "text": ""}
    closest, trace = score(
        items, facts, who, question, encoder=encoder, weights={"Q": 1.0}, relevance=1.0
    )
    if not question or trace["mode"] != "bge-m3":
        return [], trace
    closest, trace["alignment"] = prioritize(question, closest, trace["candidates"], subject=subject)
    return closest, trace


def recommend(b, pack, d, agent=None, *, encoder=None):
    start = perf_counter()
    facts, items = pool(pack, agent)
    pool_version = sha256(" ".join(t["signature"] for t in items).encode()).hexdigest()[
        :16
    ]
    who = taste(b, d, subject=pack["title"])
    matches, lookup = (
        match_question(b.question, facts, items, encoder=encoder, subject=pack["title"])
        if b.question
        else ([], {})
    )
    # 题库预审与当次编剧边界可能不同。保留原问检索，在给出创作建议前先核对题面的操作前提。
    held_topics = []
    if b.personalize:
        from .claim_limits import topic_risks
        usable = []
        for item in items:
            clues = {i:facts[i]["claim"] for i in item["evidence"]}
            concerns = topic_risks(item["question"], clues)
            if concerns:
                held_topics.append({"topic_id":item["topic_id"], "reasons":concerns})
            else:
                usable.append(item)
        items = usable
    if b.angle in ANGLES and not b.question:
        items = [
            t for t in items if any(facts[i]["angle"] == b.angle for i in t["evidence"])
        ]
    if who["excluded"]:
        items = [
            t
            for t in items
            if not any(facts[i]["angle"] in who["excluded"] for i in t["evidence"])
        ]
    if b.question:
        # 直答参考单独展示。延伸项去掉最相似题和原句，防止把答题复述成新建议。
        first = matches[0]["topic_id"] if matches else None
        items = [
            t
            for t in items
            if t["topic_id"] != first
            and normalize(t["question"]).strip("？?")
            != normalize(b.question).strip("？?")
        ]
    selected, report = score(items, facts, who, b.question, encoder=encoder,
                             votes=b.votes if b.history_context else ())
    if b.history_context and b.votes and not (b.question or b.topic_id or b.angle in ANGLES):
        from .feedback_order import promote
        selected, report["feedback_order"] = promote(selected, report["candidates"], b.votes, who.get("explicit",[]))
    if not (b.question or b.topic_id or b.angle in ANGLES or report["feedback"].get("count")) and len(who["explicit"]) == 2:
        from .coverage_choice import balance
        selected, report["coverage"] = balance(selected, report, who["explicit"], gap=CONFIG["paired_gap"])
    report.update(
        matches=matches,
        held_topics=held_topics,
        question_lookup=lookup,
        version=KB["version"],
        encoder=encoder_status()["version"],
        subject=pack["title"],
        config=CONFIG,
        pool_version=pool_version,
        elapsed_ms=round(1000 * (perf_counter() - start), 2),
        displayed=[t["topic_id"] for t in selected],
        requested=b.topic_id or None,
        signals={k: v for k, v in who.items() if k != "text"},
        selected=None,
        cited=[i for i in facts],
        topics=selected,
        hand_question=bool(b.question),
    )
    return selected, report
