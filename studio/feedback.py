"""本机显式反馈。只影响已经合资格的备选题次序，永不参与主问题检索或证据校验。"""

from __future__ import annotations

from collections import Counter

HALF_LIFE = 8
PRIOR = 2.0
MAX_WEIGHT = 0.18


def posterior(events):
    """
    按新到旧去重，每题一票。每条反馈的总权重为一，同题多视角等分。
    对称 Beta(1,1) 先验。新观察不足时向中性收缩。
    """
    bias = Counter()
    mass = Counter()
    marks = {}
    for e in events:
        if e.topic_id in marks:
            continue
        kinds = set(e.angles)
        if not kinds:
            continue
        w = 2 ** (-len(marks) / HALF_LIFE) / len(kinds)
        sign = 1 if e.vote == "more" else -1
        marks[e.topic_id] = sign
        for k in sorted(kinds):
            mass[k] += w
            bias[k] += sign * w
    return ({k: bias[k] / (PRIOR + mass[k]) for k in mass}, marks)


def add_signal(items, events):
    shifts, marks = posterior(events)
    if not marks:
        return {}
    age = {topic_id: i for i, topic_id in enumerate(marks)}
    values = []
    for t in items:
        broad = sum(
            fraction * shifts.get(k, 0.0) for k, fraction in t["angles"].items()
        )
        mark = marks.get(t["topic_id"], 0)
        # 同题以直接反馈为主，跨文物只迁移视角，不迁移问题、史料或推断出的人物身份。
        direct = 0.8 * 2 ** (-age[t["topic_id"]] / HALF_LIFE) if mark else 0.0
        movement = direct * mark + (1 - direct) * broad
        values.append((1 + movement) / 2)
    used = bool(values) and max(values) - min(values) > 1e-10
    if used:
        for t, v in zip(items, values, strict=True):
            t["features"]["H"] = v
    return {
        "count": len(marks),
        "used": used,
        "by_angle": {k: round(v, 4) for k, v in shifts.items()},
    }


def blend(weights, report):
    if not report.get("used"):
        return weights
    # 只有反馈可用时按其排序；正常有画像时保留原画像内部比例。
    h = MAX_WEIGHT if weights else 1.0
    return {k: w * (1 - h) for k, w in weights.items()} | {"H": h}
