"""负反馈后的展示顺序。只在既有三题内调整首选，保留所有候选和初排分。"""

from .feedback import HALF_LIFE

VERSION = "evidence-diversion-1"
MAX_GAP = 0.05


def promote(selected, candidates, events, explicit):
    if len(selected) < 2 or not events:
        return selected, {}
    marks = {}
    for event in events:
        marks.setdefault(event.topic_id, (event.vote, len(marks)))
    rows = {t["topic_id"]: set(t["evidence"]) for t in candidates}
    down = {
        k: (rows[k], 2 ** (-age / HALF_LIFE))
        for k, (vote, age) in marks.items()
        if k in rows and vote == "less"
    }
    first = selected[0]
    key = first["topic_id"]
    if not down or marks.get(key, ("",))[0] == "more":
        return selected, {}
    same = rows[key]
    near = []
    for k, (ids, decay) in down.items():
        common = len(same & ids)
        # 一条共用的年代或器名不足以推断题意雷同。
        if k == key or (common >= 2 and common / len(same | ids) >= 2 / 3):
            near.append((k, decay))
    if not near:
        return selected, {}
    ceiling = MAX_GAP * max(decay for _, decay in near)
    explicit = set(explicit)

    def eligible(t):
        tid = t["topic_id"]
        if tid in down or first["score"] - t["score"] > ceiling + 1e-12:
            return False
        if any(rows[tid] & down[k][0] for k, _ in near):
            return False
        if len(explicit & set(t["angles"])) < min(
            1, len(explicit & set(first["angles"]))
        ):
            return False
        return True

    choices = [t for t in selected[1:] if eligible(t)]
    result = {
        "version": VERSION,
        "applied": False,
        "before": key,
        "limit": ceiling,
        "matching": [k for k, _ in near],
    }
    if not choices:
        return selected, result
    switch = max(choices, key=lambda t: t["score"])
    result.update(
        applied=True,
        after=switch["topic_id"],
        loss=first["score"] - switch["score"],
        reason="首选已避开与「少推荐」题目重合的依据，换一个观察点",
    )
    return [switch] + [t for t in selected if t is not switch], result
