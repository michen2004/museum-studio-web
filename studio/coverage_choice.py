"""补足两项明确兴趣的展示机会。拒绝牺牲首题、可靠性和事实多样性。"""

from itertools import combinations


def overlap(options):
    """前三题两两基于事实编号的高重合数量。"""
    sets = [set(row["evidence"]) for row in options]
    return sum(2 * len(a & b) >= len(a | b) for a, b in combinations(sets, 2))


def represented(options):
    return {tag for row in options for tag in row["angles"]}


def balance(top, trace, explicit, *, gap):
    """只允许在最后一轮用接近原方案的候选覆盖遗漏的明确兴趣。"""

    if not 0 <= gap <= 1:
        raise ValueError("末轮差值应在 0 到 1")

    def stop(reason):
        return top, {"applied": False, "reason": reason}

    if len(top) != 3 or len(explicit) != 2 or len(set(explicit)) != 2:
        return stop("要求三道题与两项明确兴趣")
    if len(trace.get("rounds", [])) != 3 or trace.get("mode") != "bge-m3":
        return stop("缺少可比的末轮得分")
    need = set(explicit)
    covered = represented(top)
    if need <= covered:
        return stop("已有两项兴趣")
    old = top[-1]
    prefix = top[:2]
    last_scores = trace["rounds"][-1]
    previous = last_scores[old["topic_id"]]
    before = overlap(top)
    alternatives = []
    for row in trace["candidates"]:
        key = row["topic_id"]
        if key not in last_scores or key == old["topic_id"]:
            continue
        options = prefix + [row]
        if not need <= represented(options):
            continue
        if (
            previous - last_scores[key] > gap + 1e-8
            or old["score"] - row["score"] > gap + 1e-8
        ):
            continue
        if overlap(options) > before:
            continue
        alternatives.append(row)
    if not alternatives:
        return stop("没有能补足兴趣且符合得分与去重限制的候选")
    best = min(
        alternatives,
        key=lambda t: (-last_scores[t["topic_id"]], -t["score"], t["topic_id"]),
    )
    return prefix + [best], {
        "applied": True,
        "reason": "第三题补充" + "、".join(sorted(need - covered)),
        "original": old["topic_id"],
        "retained": best["topic_id"],
        "gap": round(previous - last_scores[best["topic_id"]], 6),
        "score_delta": round(best["score"] - old["score"], 6),
    }
