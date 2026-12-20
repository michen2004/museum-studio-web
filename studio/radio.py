"""讲解稿先连读成篇，再按可呼吸处寻找总损失最小的分镜。"""

import functools
import operator
import re
from collections import Counter

from . import voice_edit
from .cutlogic import timing_cost
from .draftchecks import DETAILS, NEGATION
from .settings import Blocked, save
from .shotbook import _weight

META = re.compile(
    r"资料|命题|编号|证据链|说明图|图示|数值|本镜|下面我们|已知|镜头|未说明|现有信息|未提及|变量|不补演|具体效果|画面|不标|不猜|不画|有据可查|开场|口播|演示|回到第一眼|没说|第一幕|第二幕|第[一二三四]镜"
)


def divide(prose, target=29, cap=41):
    """在标点处切分，保留标点及整段引语。优先整句，宁可长短搭配也不留下半句话。"""
    boundaries = [0]
    quotes = 0
    for i, c in enumerate(prose):
        if c in "「『“‘《":
            quotes += 1
        if c in "」』”’》":
            quotes = max(0, quotes - 1)
        if (
            not quotes
            and (
                c in "。！？；，、：…"
                or (c in "」』”’" and i and prose[i - 1] in "。！？")
            )
            and (i + 1 == len(prose) or prose[i + 1] not in "。？！，；：…")
        ):
            boundaries.append(i + 1)
    if boundaries[-1] != len(prose):
        boundaries.append(len(prose))
    opt = {0: (0.0, [])}
    for j, stop in enumerate(boundaries[1:], 1):
        candidates = []
        for start in reversed(boundaries[:j]):
            if stop - start > cap:
                break
            if start not in opt:
                continue
            phrase = prose[start:stop]
            if sum(x.isalnum() for x in phrase) < 7:
                continue
            # 不在一串并列名词或引出下文的冒号处轻易转镜。
            penalty = timing_cost(phrase, prose[stop:stop+20])
            score, lines = opt[start]
            candidates.append(
                (score + (_weight(phrase) - target) ** 2 + penalty, [*lines, phrase])
            )
        if candidates:
            opt[stop] = min(candidates, key=lambda obj: obj[0])
    return opt.get(len(prose), (None, []))[1]


def quality(paragraphs, brief, seconds):
    if (
        not isinstance(paragraphs, list)
        or len(paragraphs) != 4
        or any(not isinstance(s, str) or not s.strip() for s in paragraphs)
    ):
        return [], ["正文请用四段连续的口播文稿"]
    words = "".join(paragraphs)
    bad = []
    if META.search(words):
        bad.append("去掉幕后工作说明 " + "/".join(dict.fromkeys(META.findall(words))))
    if re.search(r"[a-zA-Z()（）]", words):
        bad.append("只说听众能直接听懂的中文，不读出提示")
    claims = "".join(brief["命题"].values())
    from .explain import model_issues
    bad.extend(model_issues(paragraphs, brief["命题"]))
    bad.extend(voice_edit.review(paragraphs, brief["命题"], title=brief["题名"], unit="段"))
    for m in DETAILS.finditer(words):
        if m.group() not in claims and not NEGATION.search(words[: m.start()]):
            bad.append("没有根据的部位或动作 " + m.group())
    normalized = re.sub(r"[^\u4e00-\u9fff0-9]", "", words)
    repeats = Counter(normalized[i : i + 10] for i in range(len(normalized) - 9))
    repeated = next(
        (
            phrase
            for phrase, n in repeats.items()
            if n > 1 and phrase not in brief["题名"]
        ),
        "",
    )
    if repeated:
        bad.append(f"不要重复相同的句子「{repeated}」")
    groups = [divide(s.strip()) for s in paragraphs]
    lines = functools.reduce(operator.iadd, groups, [])
    if not all(groups):
        bad.append("请用口语短句，勿写超过四十字不带停顿的长句")
    if all(groups):
        speech = sum(_weight(s) for s in lines) / 4.35
        gap = (seconds - speech) / len(lines)
        if gap > 2.37 or gap < 0.3:
            bad.append(
                f"实际共{len(normalized)}个汉字，预计朗读{speech:.0f}秒。目标约{round(seconds * 3.3)}个汉字，"
                + (
                    "请补进具体的观察步骤、生活提问、思想实验，避免复述。"
                    if gap > 2.37
                    else "请适当删去不必要的过渡。"
                )
            )
    return lines, bad


def narration(brief, seconds, agent, folder):
    task = {
        k: brief[k]
        for k in (
            "题名",
            "命题",
            "限制",
            "实验约定",
            "重写提示",
            "必答分问",
            "intent",
            "angle",
            "depth",
            "lens",
            "style",
        )
        if k in brief
    }
    task.update(口播目标字数=round(seconds * 3.3), 约用句数=round(seconds / 4.8))
    task["连读要求"] = voice_edit.guidance(brief["命题"])
    for n in range(4):
        raw = agent.ask(
            "博物馆声音撰稿人",
            "给一位真实观众写可以一口气听完的中文博物馆广播随笔。学会在讲解里藏一个小故事。"
            "只写嘴里要说的话，朋友般自然，不要任何幕后或技术说明。不要用条目和讲义腔。"
            "开头一个平常的生活瞬间引出疑问，让听众有意外感。用第二人称让听众自己试，不编造自己亲历的回忆。说清器名，用可见细节引着他走，"
            "每一次停下来都是因为刚才的发现还解释不了另一件事。最后给出直接答案，让第一句有新的意味。"
            "可以邀请听众在当下做一个假想的小实验，用日常经历理解原理。假设要明说‘想象’或‘假如’。"
            "旁白切忌一味谨慎地重复声明不确定性。不清楚的事情就避开。支持边界转为一句简练易懂的解释。"
            "结尾段不再重复前文已交代的关系。给观众一个可以自己试试的观察方法、简单的小谜题，或者一个令人难忘的日常意象。"
            "只许用命题中确证的部件、行为和结果。不能从活动推出旋转、从中空推出接合位置。不要描述文物未写明的构件、姿势、运动方式。"
            "不要发明历史人物、台词、场景，也不编造发现时的动作。避免套话，避免连续使用你看、再看、于是、原来。"
            "读者应能听懂具体原理，听见一份好奇。尽量短句，长短相间，避免同一结论在不同段落出现。"
            '输出 {"title":"有画面感的新片名","paragraphs":["引起好奇的正文","第一次发现的正文","转折的正文","回应与余味的正文"]}。'
            "若给了退回意见，保留好的段落，针对问题改写再完整返回。",
            task,
            min(5600, 1200 + seconds * 9),
            True,
        )
        lines, errors = quality(raw.get("paragraphs"), brief, seconds)
        save(folder / f"radio-{n}.json", {"raw": raw, "lines": lines, "issues": errors})
        title = raw.get("title")
        if not errors:
            return lines, title.strip() if isinstance(title, str) and 2 <= len(
                title.strip()
            ) <= 16 else brief["题名"][:16]
        task.update(退回意见=errors, 上一版=raw.get("paragraphs", []))
        agent.log("write", "连读复查 · " + errors[0][:114])
    raise Blocked("完整口播复核未通过 · " + errors[0])
