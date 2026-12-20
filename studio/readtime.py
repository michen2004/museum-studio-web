"""在多镜返修前把全稿时长约束分到每一镜；在候选中联合选择完整的可朗读段落。"""

from __future__ import annotations

from . import prose, beats, diction

SETTING = (
    "每一镜提供两种均已修复问题的完整可播句子，A简洁、B在同一事实范围内略充分。"
    "两案的措辞和断句要有变化；不要把B写成A加一句空话。勿增加观察方位、推理、评价套话、文献未载细节。"
    "只用一个JSON，键仅为指定镜号字符串，值是含两句的数组。每一句含标点5至48字。"
    "遵守合计口播窗口，程序将选每镜一个方案并独立重审。"
)


def window(task, lines, pending):
    cfg = task.get("口播预算", {})
    if not task.get("故事分镜优化") or not all(
        cfg.get(k) for k in ("最少口播字数", "目标口播字数", "最多口播字数")
    ):
        return {}
    left = sum(prose.units(s) for i, s in enumerate(lines, 1) if i not in pending)
    ceiling = len(pending) * 42
    low = min(ceiling, max(4 * len(pending), cfg["最少口播字数"] - left))
    high = min(ceiling, max(low, cfg["最多口播字数"] - left))
    mid = max(low, min(high, cfg["目标口播字数"] - left))
    return {
        "未改镜已占": left,
        "待修镜合计下限": low,
        "待修镜合计目标": mid,
        "待修镜合计上限": high,
    }


def provision(data, numbers, lines):
    data["口播窗口"] = numbers
    cards = data["逐镜工作"]
    lengths = {k: prose.units(lines[int(k) - 1]) for k in cards}
    for i in range(max(0, numbers["待修镜合计目标"] - sum(lengths.values()))):
        k = min(lengths, key=lambda k: (
            lengths[k] >= 42,
            bool(cards[k].get("过渡镜")) and lengths[k] >= 22,
            lengths[k], int(k)
        ))
        lengths[k] += 1
    for i in range(max(0, sum(lengths.values()) - numbers["待修镜合计目标"])):
        k = max(lengths, key=lambda k: (lengths[k], -int(k)))
        lengths[k] -= 1
    for k, card in cards.items():
        card["去标点建议字数"] = lengths[k]


def overlap(a, b):
    """只为候选排次，保留后续完整的相邻语义和事实审核。"""
    if beats.shared_clause(a, b):
        return 30.0

    def pieces(line):
        text = prose.letters(line)
        return {text[j : j + 3] for j in range(len(text) - 2)}

    x, y = pieces(a), pieces(b)
    return 5 * len(x & y) / max(1, min(len(x), len(y)))


def select(lines, choices, limits):
    """按累计字数和上一句做动态规划。同样的词数与末句只保留相邻复述风险较小的组合。"""
    if not choices:
        return {}
    keys = sorted(choices)
    # 最多两条备选，异常返回的多余项不得扩大搜索量。
    states = {(0, ""): (0.0, ())}
    for pos, k in enumerate(keys):
        next_states = {}
        for variant in choices[k][:2]:
            size = prose.units(variant)
            edge = (
                overlap(variant, lines[k])
                if k < len(lines) and k + 1 not in choices
                else 0.0
            )
            for (total, prev), (prior, seq) in states.items():
                prev = (
                    prev
                    if pos and keys[pos - 1] == k - 1
                    else lines[k - 2]
                    if k > 1
                    else ""
                )
                cost = prior + edge + (overlap(prev, variant) if prev else 0.0)
                key = (total + size, variant)
                if key not in next_states or next_states[key][0] > cost:
                    next_states[key] = (cost, seq + (variant,))
        states = next_states

    def price(row):
        (n, _), (cost, seq) = row
        proposed = lines.copy()
        for k, s in zip(keys, seq, strict=True):
            proposed[k - 1] = s
        miss = max(0, limits["待修镜合计下限"] - n, n - limits["待修镜合计上限"])
        return (
            miss,
            len(diction.flags(proposed)),
            cost + 0.025 * abs(n - limits["待修镜合计目标"]),
        )

    _, (_, seq) = min(states.items(), key=price)
    return dict(zip(keys, seq, strict=True))
