"""成组查旁白口头禅。只动同一片中密集重复的提示语，不按器名或史料词频改写。"""

from __future__ import annotations

import math
import re

from .settings import save


# 直接引文和明确标注的转述不应变成语言训练素材。
QUOTED = re.compile(r'“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"')
FORMULAS = {
    "自报感受": re.compile(
        r"(?:在我看来|我(?:自己)?(?:觉得|认为|以为|想起)|给我的感觉|在我眼(?:里|中)|在我的眼(?:里|中))"
    ),
    "反复招呼观众": re.compile(
        r"(?:你|您|大家|我们)(?:再|先|不妨|一起|仔细|接着|可以|现在|来){0,2}(?:看[看向到这那一，。]|试试|想想|注意|想象|会发现|有没有想过)"
    ),
    "播报目光": re.compile(
        r"(?:视线|眼光|目光|视野)(?:又|先|从|再|顺|会|在|沿|也|还|移|就|只|转|落|停|跟|离|向|滑|回|被)|(?:让|把|将|随|引导|吸引|牵着|带着|带动|留住|接住)(?:我们|你|您|观众)?的?(?:视线|目光)"
    ),
    "重复指挥镜头": re.compile(
        r"(?:不妨|请|我们|让我们)?(?:把|将)?镜头(?:拉|摇|推|移|切|转|再|先|缓|沿|让|带|绕)|(?:走近|退后|凑近|换个角度|放大|拉近)(?:一些|一点)?(?:来看|看看|看|再看)"
    ),
    "解说套语": re.compile(
        r"(?:不难发现|值得一提的是|众所周知|不禁让人|无声地?诉说|沉默的见证|跨越时空|见证了历史|仿佛在诉说|穿越千年)"
    ),
}


def crowded(lines):
    n = len(lines)
    # 短片允许两处自然呼应。指明观察者有时是必须的，阈值更宽松。
    hits = []
    plain = [QUOTED.sub("□", str(line)) for line in lines]
    for kind, pat in FORMULAS.items():
        indices = [i for i, line in enumerate(plain, 1) if pat.search(line)]
        limit = max(2, math.ceil(n * (0.33 if kind == "播报目光" else 0.16)))
        if len(indices) <= limit:
            continue
        # 优先保留开场、收束以及中间等距的几处。保留「我觉得」自身不构成证据。
        retain = {
            indices[round(i * (len(indices) - 1) / (limit - 1))] for i in range(limit)
        }
        hits.append(
            {
                "kind": kind,
                "indices": indices,
                "limit": limit,
                "repair": [i for i in indices if i not in retain],
            }
        )
    return hits


def notes(lines):
    return [
        f"第{'、'.join(map(str, h['indices']))}镜{h['kind']}过密。全片至多{h['limit']}处。"
        for h in crowded(lines)
    ]


def flags(lines):
    advice = {}
    for h in crowded(lines):
        for n in h["repair"]:
            advice.setdefault(n, []).append(h["kind"])
    return [
        dict(
            item="口播措辞",
            status="退回",
            index=n,
            quote=lines[n - 1],
            reason="、".join(advice[n])
            + "在全片多次重复。把观察对象当主语，让声音承接上一句。保留推测程度与直接依据，不能把感受改成客观结论。",
        )
        for n in sorted(advice)
    ]


def polish(agent, lines, task, valid, folder):
    """最多一次定向润色。新句须经全片、史实、逐对和答题复核，不能直接交付。"""
    fixes = flags(lines)
    if not fixes:
        return lines
    targets = {str(r["index"]) for r in fixes}
    relevant = task.get("逐镜可讲内容", {})
    table = {str(i): line for i, line in enumerate(lines, 1)}
    data = {
        "现稿": table,
        "观众要问": task.get("提问"),
        "口头禅": notes(lines),
        "待改": {
            k: {"原句": v, "核准事实": relevant.get(k, [])}
            for k, v in table.items()
            if k in targets
        },
        "片尾要求": task.get("要点", {}),
    }
    agent.log("review", f"旁白话头重复 · 统改 {len(targets)} 句，逐镜保留事实及其限定")
    result = agent.ask(
        "旁白语言编辑",
        "同一口头禅在多处出现。保留原稿中有现场感的句子，只打磨待改部分，让人听见一段完整的讲述。"
        "从上句末尾的一件物或一个动作接起，切换句型。不复述镜头路径，不反复声明自己在发表观感。"
        "不能只是把同一套话换成另一套，更不能借删主观词把比喻写成事实。仍然区分物件、观众感受和假设，"
        "保留主语、从属关系、前提、程度和结论。确实需要时写出谁在看，绝不让器物凭空活动。禁止新数字和未记录的历史。"
        "每句尽量保持原来字数上下五字。输出JSON，只有待改镜号字符串为键，值为改好的完整旁白，不要解释。",
        data,
        min(4800, 300 + 110 * len(fixes)),
    )
    proposed = list(lines)
    if isinstance(result, dict) and set(result) <= targets:
        for k, v in result.items():
            if valid(v) and abs(len(v) - len(table[k])) <= 12:
                proposed[int(k) - 1] = v
    used = len(flags(proposed)) < len(fixes)
    save(
        folder / "language-edit.json",
        {
            "before": crowded(lines),
            "candidate": proposed,
            "after": crowded(proposed),
            "used": used,
        },
    )
    return proposed if used else lines
