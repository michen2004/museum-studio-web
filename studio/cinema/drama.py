"""识别对手戏中拿动作提示填充对白的风险。只提供修订线索，不以关键词判史实。"""

import re
from collections import defaultdict


# 先排除说话、感受和愿望。第三人信息、条件句不在默剧测试范围。
_STAGE = re.compile(
    r"(?:我|你|咱们?|我们|你们)(?:把|又|还|刚|先|正|只|没|可|就|倒|刚才|才|的|这只|那只|双|左|右){0,3}"
    r"(?:手(?:上|里|指|心|背)?|眼(?:睛)?|头|指头|脚|袖口|衣袖|笔尖|针脚|.{0,4}?"
    r"(?:拿|捏|攥|压|贴|遮|盖|挪|松|放|补着|低头|抬头|捧|并排|停在|摆|摸|搁|握|伸|递|推|收|抬|按|翻|指着|写了))"
)
_REASON = re.compile(
    r"怕|担心|害怕|想|敢|肯|宁可|舍得|盼|愿|答应|记得|记不住|如果|倘若|要是|岂|难道|可得|答我|能不能|该不该|怎敢|不忍|心疼|你以为|本想|以为"
)
_PART = re.compile(
    r"手指|手背|手心|手上|掌心|指尖|指头|左手|右手|双手|手|针[尖脚]|袖[口子]|衣袖|眼睛|眼神|目光|嘴唇|嘴角|眼角|眉头|眉心|笔尖"
)
_GROUPS = (
    ("手", "手指 手背 手心 手上 掌心 指尖 指头 左手 右手 双手 手"),
    ("视线", "眼睛 眼神 目光 眼角"),
    ("袖", "袖口 袖子 衣袖"),
    ("针", "针尖 针脚"),
    ("嘴", "嘴唇 嘴角"),
    ("眉", "眉头 眉心"),
)
_EQUIV = {term: key for key, group in _GROUPS for term in group.split()}


def cues(acts):
    """按全片行号报告。只把成组出现、跨幕反复的意象给主编，不干预单次表意。"""
    marks, motifs = [], defaultdict(list)
    n = 0
    for act in acts:
        for row in act:
            n += 1
            if row["who"] == "旁白":
                continue
            line = row["say"]
            if _STAGE.search(line) and not _REASON.search(line):
                marks.append(n)
            for noun in dict.fromkeys(_EQUIV.get(w, w) for w in _PART.findall(line)):
                motifs[noun].append(n)
    crowded = {k: v for k, v in motifs.items() if len(v) >= max(4, n * 0.19)}
    groups = [i for i in marks if any(0 < abs(j - i) <= 2 for j in marks)]
    return {
        "stage_lines": marks,
        "dense": groups,
        "motifs": crowded,
        "needs_edit": bool(
            crowded or len(groups) >= 3 or len(marks) >= max(4, n * 0.22)
        ),
    }


def critique(report):
    return (
        len(report["clusters"]),
        len(report["pairs"]),
        len(report.get("acting", {}).get("dense", [])),
        sum(len(v) - 2 for v in report.get("acting", {}).get("motifs", {}).values()),
    )


def workprint(acts):
    from ..echoes import for_draft

    report = for_draft(acts)
    report["acting"] = cues(acts)
    return report


def reblock(shots, folder):
    """每次改戏之后重算机位，交给下一轮史审。不能让旧机位覆盖修订后的动作。"""
    from .dialogue import align
    from .coverage import arrange

    if not any(s.get("act") for s in shots) or any(
        s.get("plate") or s.get("key_action") or s.get("lock") for s in shots
    ):
        return set()
    before = [(s.get("frame"), s.get("camera")) for s in shots]
    sides = {
        s["actor"]: int(s["axis"]["screen"] == "右") for s in shots if s.get("axis")
    }
    if sides:
        align(shots, sides)
    arrange(shots, folder)
    return {
        i
        for i, (s, old) in enumerate(zip(shots, before, strict=True), 1)
        if (s.get("frame"), s.get("camera")) != old
    }
