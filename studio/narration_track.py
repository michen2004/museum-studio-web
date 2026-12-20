"""档案与新写解说的纯文本节奏预排。只标建议入出点，不产生或仿造录音时码。"""

import math
import re
from copy import deepcopy
from itertools import pairwise
from unicodedata import normalize

# 口播字/秒（扣除句内停顿）。以项目既有普通话档案稿为参考，均为预排参数。
_BASE = 3.72
_MIN_RATE = 3.0
_MAX_RATE = 4.9
_TONES = {
    "低声": 0.93,
    "感慨": 0.94,
    "好奇": 1.02,
    "轻快": 1.055,
    "坚定": 1.04,
    "紧张": 1.09,
}
_PAUSE = {
    "、": 0.09,
    "，": 0.14,
    ",": 0.14,
    "：": 0.15,
    ":": 0.15,
    "—": 0.18,
    "；": 0.22,
    ";": 0.22,
    "。": 0.3,
    ".": 0.3,
    "？": 0.34,
    "?": 0.34,
    "！": 0.3,
    "!": 0.3,
    "…": 0.4,
}


def _number(m):
    """与 audio.normalize 的中文读数口径一致，只换算长度，不导入音频引擎。"""
    whole, frac = m.groups()
    size = len(whole)
    if size in (2, 3) and not whole.startswith("0"):
        # 十、二十一、一百零六等。四位以上逐位读。
        value = int(whole)
        tail = value % 100
        size = 2 * int(value >= 100)
        if tail >= 10:
            size += 1 + int(value >= 20) + int(tail % 10 != 0)
        elif tail:
            size += 1 + int(value >= 100)
    return "字" * (size + (1 + len(frac) if frac else 0))


def _speech(line):
    text = normalize("NFKC", line["text"].replace("²", "平方").replace("°", "度"))
    text = re.sub(r"(\d+)(?:[.](\d+))?", _number, text)
    count = sum(c.isalnum() for c in text)
    if not count:
        raise ValueError("没有可估算的口播字")
    # 句末留白在镜头边界统一计算。连续标点只算一次。
    pause = pending = 0.0
    seen = False
    for ch in text:
        if ch.isalnum():
            pause += pending
            pending = 0.0
            seen = True
        elif seen:
            pending = max(pending, _PAUSE.get(ch, 0.0))
    tone = line.get("tone") or ""
    factor = next((v for word, v in _TONES.items() if word in tone), 1.0)
    if factor == 1.0 and re.search("轻声|缓慢|放慢|迟疑|低沉", tone):
        factor = 0.96
    # 短句有起音开销，长句的连续发音略快。句内标点停顿不随整体提速压缩。
    natural = _BASE * factor * (1 + max(-0.018, min(0.018, (count - 30) * 0.0015)))
    return count, count / natural, 0.08 + pause


def before_cut(shots, duration):
    """统稿后再估读一次。按实有内容提出缺口，不用改变语速填补空白。"""
    if (
        not shots
        or not duration
        or any(
            s.get("actor")
            or len(s["lines"]) != 1
            or s["lines"][0].get("speaker") != "旁白"
            or "start" in s["lines"][0]
            for s in shots
        )
    ):
        return []
    rows = [_speech(s["lines"][0]) for s in shots]
    active = sum(v for _, v, _ in rows)
    internal = sum(v for _, _, v in rows)
    tempo = min(1.08, max(1.0, active / max(0.1, duration * 0.86 - internal)))
    return [speaking / tempo + pause for _, speaking, pause in rows]


def feedback(shots, duration):
    lengths = before_cut(shots, duration)
    if not lengths:
        return []
    reading = sum(lengths)
    if reading < duration * 0.8:
        extra = max(1, round((duration * 0.84 - reading) * _BASE))
        return [
            f"统稿后旁白预计只有{reading:.1f}秒，片长{duration}秒。请在不同的观察或对照镜补约{extra}字。"
            "用已核准的部位、观察方法、条件和结果，补出之前遗漏的解释步骤。保留答题和镜号，禁止复述、无据细节或放慢凑时长。"
        ]
    if reading + len(shots) * 0.34 > duration:
        return ["口播过密，保留主语和条件，删去非必要过渡，为每次换气留出空间。"]
    return []


def _balance(spare, chapters, bounds):
    """分配已经存在的静音帧，不改变任何一句的语速或所属镜头。

    设每镜前留白为 x，后留白为 spare-x。跨镜停顿 g 为前镜后留白与后镜前留白之和。
    最小化 sum(g² / w) + 0.12 sum((x - 初值)²)，让相邻停顿按章节权重分布。
    每次只调整一处切点两边的分配，整数取整后仍严格守住每镜边界。
    """
    n = len(spare)
    weights = [0.67, *(1.15 if a != b else 1.0 for a, b in pairwise(chapters)), 1.20]
    initial = []
    for i, slack in enumerate(spare):
        left = weights[i] * (1 if i == 0 else 0.4)
        right = weights[i + 1] * (1 if i == n - 1 else 0.6)
        initial.append(slack * left / (left + right))

    def clamp(i, x):
        before, after = bounds[i]
        return max(before, min(spare[i] - after, round(x)))

    lead = [clamp(i, t) for i, t in enumerate(initial)]
    for sweep in range(48):
        changed = False
        for i in range(n) if sweep % 2 == 0 else reversed(range(n)):
            prev = spare[i - 1] - lead[i - 1] if i else 0
            upcoming = lead[i + 1] if i < n - 1 else 0
            a, b = 1 / weights[i], 1 / weights[i + 1]
            optimum = (b * (spare[i] + upcoming) - a * prev + 0.12 * initial[i]) / (
                a + b + 0.12
            )
            fresh = clamp(i, optimum)
            if fresh != lead[i]:
                changed = True
                lead[i] = fresh
        if not changed:
            break
    return lead


def _skip(plan, status, reason, index=0):
    issues = (
        []
        if status == "skipped"
        else [{"index": index, "code": "timing", "message": reason}]
    )
    return plan, {
        "applied": False,
        "estimated": False,
        "status": status,
        "reason": reason,
        "issues": issues,
    }


def propose(plan):
    """返回独立计划与预排报告。原台词不变，rehearsal 的绝对帧采用左闭右开区间。

    status 为 estimated 或 review 时可展示预排。review 表示有待复核的估算风险。
    skipped 与 invalid 均不写时码。任何结果均不能代替录音后的 archive_timing。
    """
    result = deepcopy(plan)
    if not isinstance(result, dict):
        return _skip(result, "invalid", "计划格式不正确。")
    if result.get("mode") not in ("馆藏档案纪实", "新写四幕"):
        return _skip(result, "skipped", "仅为档案与纯旁白解说预排。")
    if result.get("mode") == "新写四幕" and any(
        s.get("actor")
        or len(s.get("lines") or []) != 1
        or s["lines"][0].get("speaker") != "旁白"
        for s in result.get("shots") or []
        if isinstance(s, dict)
    ):
        return _skip(result, "skipped", "含对白或空镜，按原有表演调度。")
    review = result.get("review", {})
    if not isinstance(review, dict):
        return _skip(result, "invalid", "缺少有效的审校记录。")
    if review.get("pace"):
        return _skip(result, "skipped", "已有音轨节奏记录，沿用实测时码。")
    shots = result.get("shots")
    fps = result.get("fps", 24)
    duration = result.get("duration")
    if not isinstance(shots, list) or not shots:
        return _skip(result, "invalid", "缺少镜头。")
    if (
        type(fps) is not int
        or fps <= 0
        or type(duration) not in (int, float)
        or not math.isfinite(duration)
        or duration <= 0
    ):
        return _skip(result, "invalid", "帧率或计划时长无效。")
    rows = []
    pos = 0
    for i, s in enumerate(shots, 1):
        if not isinstance(s, dict):
            return _skip(result, "invalid", "镜头格式错误。", i)
        lines = s.get("lines")
        if (
            not isinstance(lines, list)
            or len(lines) != 1
            or not isinstance(lines[0], dict)
        ):
            return _skip(result, "invalid", "档案纪实每镜应有一条旁白。", i)
        line = lines[0]
        if "start" in line or "end" in line:
            if "start" not in line or "end" not in line:
                return _skip(
                    result, "invalid", "台词时码残缺，不能混排估时与实测时码。", i
                )
            return _skip(result, "skipped", "已有台词时码，整片不叠加预排。")
        if (
            line.get("speaker", "旁白") != "旁白"
            or not isinstance(line.get("text"), str)
            or not isinstance(line.get("tone", ""), str)
        ):
            return _skip(result, "invalid", "档案旁白内容或表演提示格式不正确。", i)
        start, end = s.get("start"), s.get("end")
        if (
            type(start) is not int
            or type(end) is not int
            or start != pos
            or end <= start
            or type(s.get("frames", end - start)) is not int
            or type(s.get("index", i)) is not int
            or s.get("frames", end - start) != end - start
            or s.get("index", i) != i
        ):
            return _skip(result, "invalid", "原镜号或帧时间轴不连续。", i)
        try:
            rows.append(_speech(line))
        except ValueError as exc:
            return _skip(result, "invalid", str(exc), i)
        pos = end
    if pos != round(duration * fps):
        return _skip(result, "invalid", "原镜头帧数之和与计划时长不一致。")

    # 保留自然口播时长。仅对密稿有限提速，不为填满空白而放慢朗读。
    active = sum(syllable for _, syllable, _ in rows)
    internal = sum(t for _, _, t in rows)
    budget = duration * 0.86 - internal
    tempo = max(1.0, min(1.08, active / budget if budget > 0 else 1.08))
    lengths = []
    spare = []
    bounds = []
    for i, (s, (count, articulation, pause)) in enumerate(
        zip(shots, rows, strict=True)
    ):
        before = max(1, round((0.24 if i == 0 else 0.085) * fps))
        after = max(1, round((0.42 if i == len(shots) - 1 else 0.085) * fps))
        available = s["end"] - s["start"] - before - after
        # 局部拥挤时预留短暂呼吸。额外加速不超过 7%，不压缩句内标点。
        shortest = max(
            math.ceil(count * fps / _MAX_RATE),
            round((articulation / (tempo * 1.07) + pause) * fps),
        )
        longest = math.floor(count * fps / _MIN_RATE)
        if shortest > longest:
            return _skip(
                result, "invalid", "口播过短或句内标点过密，无法自然预排。", i + 1
            )
        if shortest > available:
            return _skip(
                result,
                "invalid",
                "镜头容不下自然朗读与必要停顿，请缩句或调整镜长。",
                i + 1,
            )
        frames = max(
            shortest,
            min(longest, available, round((articulation / tempo + pause) * fps)),
        )
        lengths.append(frames)
        spare.append(s["end"] - s["start"] - frames)
        bounds.append((before, after))

    chapters = [s.get("chapter") for s in shots]
    lead = _balance(spare, chapters, bounds)
    lines = []
    for i, (s, frames, row) in enumerate(zip(shots, lengths, rows, strict=True)):
        start = s["start"] + lead[i]
        rehearsal = {
            "start": start,
            "end": start + frames,
            "rate": round(row[0] * fps / frames, 3),
        }
        # 即使上游复用了同一行对象，各镜也必须持有彼此独立的绝对时码。
        s["lines"] = [{**s["lines"][0], "rehearsal": rehearsal}]
        lines.append(
            {
                "index": i + 1,
                "units": row[0],
                "lead": lead[i],
                "tail": spare[i] - lead[i],
                **rehearsal,
            }
        )

    boundaries = [
        lead[0],
        *(a["tail"] + b["lead"] for a, b in pairwise(lines)),
        lines[-1]["tail"],
    ]
    kinds = [
        "片头",
        *("转章" if a != b else "镜间" for a, b in pairwise(chapters)),
        "片尾",
    ]
    pauses = []
    issues = []
    for i, (kind, gap) in enumerate(zip(kinds, boundaries, strict=True)):
        idx = min(i + 1, len(shots))
        pauses.append(
            {"index": idx, "kind": kind, "frames": gap, "seconds": round(gap / fps, 3)}
        )
        if gap > 2.5 * fps:
            issues.append(
                {
                    "index": idx,
                    "code": "pause",
                    "message": f"{kind}预计留白 {gap / fps:.2f} 秒，请核对内容与镜长。",
                }
            )
    voiced = sum(lengths)
    coverage = voiced / pos
    if coverage < 0.80:
        issues.append(
            {
                "index": 0,
                "code": "sparse",
                "message": "预计口播不足全片八成，建议补充有依据的内容或缩短总时长。",
            }
        )
    if (pos - voiced) * 24 < len(shots) * 8 * fps:
        issues.append(
            {
                "index": 0,
                "code": "dense",
                "message": "镜间总体换气时间过短，建议缩句或延长总时长。",
            }
        )
    return result, {
        "applied": True,
        "estimated": True,
        "status": "review" if issues else "estimated",
        "reason": "按口播字数、标点与语气预排，固定原镜长，录音后须重新测量。",
        "issues": issues,
        "fps": fps,
        "tempo": round(tempo, 4),
        "voice_seconds": round(voiced / fps, 3),
        "coverage": round(coverage, 4),
        "rate": round(sum(r[0] for r in rows) * fps / voiced, 3),
        "max_gap": round(max(boundaries) / fps, 3),
        "gaps": [p["seconds"] for p in pauses[1:-1]],
        "pauses": pauses,
        "lines": lines,
    }
