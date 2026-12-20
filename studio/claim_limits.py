"""区分功能、已知路径与机械操作。只限制新增断言，不能新增事实。"""

import re


def roles(facts):
    rows = {}
    for key, claim in facts.items():
        labels = []
        if re.search(
            r"可以|能够|用于|可(?:调|以|沿|使|供|作)|具有.{0,8}(?:功能|作用)", claim
        ):
            labels.append("功能")
        if re.search(
            r"(?:沿|经由|通过|顺着).{0,16}(?:进入|流|到达|通往|传|排|落|出)", claim
        ):
            labels.append("已描述的去向")
        if re.search(
            r"转动|旋转|平移|滑动|开合|移动|抽出|转轴|遮挡|遮光|挡住|推拉|拆卸|扣合|拼接|转向",
            claim,
        ):
            labels.append("原文写到的操作")
        if labels:
            rows[key] = labels
    return rows


def guidance(facts):
    signals = roles(facts)
    sides = (
        "把人物持物和左右肢体各自的功用分开。未在同一条核准命题明确哪只手怎样持物，不得把动作分给左手或右手，"
        "也不得用‘除了’‘还’或疑问句暗示没有记录的动作。"
        if any(re.search("[左右](?:手|臂)|持灯|持剑", v) for v in facts.values())
        else ""
    )
    if not signals:
        return sides
    return sides + (
        "材料只列功能时先解释能改变什么、各由什么部位承担。材料说到路径时只说已记载的起点、经过与去向。"
        "没有具体操作记录就不推断怎样转动、安装、开合或遮挡，不以内部中空推具体沉积部位。"
        "如举今天的生活例子，须明说是类比，不能从例子倒推出物件也采用相同机关。"
        "最好直接从核准的可见轮廓或两种作用的差别起笔。"
    )


def warnings(text, facts):
    """把明显的功能转机构说法提前退回。较弱的暗示仍由完整语义审查处理。"""
    out = []
    for key, claim in facts.items():
        m = re.search(
            r"(?:活动|可调节的|可活动的)?([\u4e00-\u9fff]{2,5})可(?:以)?调节", claim
        )
        if not m:
            continue
        noun = m[1][-2:]
        for sentence in re.split("[。！？；]", text):
            if noun not in sentence:
                continue
            if re.search(
                r"没有.{0,8}证据|没说|不能|未说明|未记录|无法|不能推断|未必|不清楚|能否|尚不|是否|未交代|未记载|不知道",
                sentence,
            ):
                continue
            for action in re.findall(
                "遮光|遮挡|遮住|挡住|开合|旋转|转动|滑动|推拉|转轴|抽拉", sentence
            ):
                if action in claim:
                    continue
                if not re.search(
                    rf"{noun}.{{0,10}}(?:靠|通过|就能|是用|则|可以|能够|便可|也能|能|能被|需要|利用|依赖|借助|要|会|一旦|只要).{{0,4}}{action}|"
                    rf"(?:只要|通过|用|靠|随着|把|将|轻轻|只需|可以|能){action}.{{0,4}}{noun}|"
                    rf"{noun}(?:的|可)?{action}",
                    sentence,
                ):
                    continue
                out.append(
                    f"{key}只支持{noun}可调节，不能补出“{action}”这一步。用两个被调节的结果作对比。"
                )
    return list(dict.fromkeys(out))


def topic_risks(question, claims):
    """筛查推荐题面暗含的先决条件。只使用本题挂接的命题，不改动用户原问。"""
    from .binding import problems

    risks = problems(question, claims)
    evidence = "".join(claims.values())
    for claim in claims.values():
        m = re.search(r"([一-鿿]{2})可(?:以)?调节", claim)
        if not m:
            continue
        noun = m[1]
        for verb in (
            "转动",
            "旋转",
            "滑动",
            "滑开",
            "推拉",
            "开合",
            "抽拉",
            "拆卸",
            "遮挡",
        ):
            action = (
                rf"(?:{verb}(?:这[个件]|活动)?{noun}|{noun}(?:的|能|可以|可)?{verb})"
            )
            if re.search(action, question) and not any(
                re.search(action, x) for x in claims.values()
            ):
                risks.append(f"本题只核准了{noun}的调节功能，题面还预设了{verb}操作。")
    for part in ("烟道", "暗孔", "通气孔", "滑轨", "转轴", "齿轮", "铰链"):
        if part in question and part not in evidence:
            risks.append(f"题面的{part}未在本题的可用依据中出现。")
    return list(dict.fromkeys(risks))


def classify(shots, pack):
    if not any(s.get("motif") == "lamp" for s in shots):
        return
    for s in shots:
        if (
            s.get("motif") != "lamp"
            or s.get("actor")
            or s.get("plate")
            or not s.get("lines")
        ):
            continue
        words = "".join(t["text"] for t in s["lines"])
        familiar = re.search("台灯|手电筒|读书时|书桌上|台历|纸片|纸面", words)
        object_claim = re.search("宫灯|宫女|右臂|这件|汉代|沉积|灯体|铭文", words)
        # 现代类比仍保留指向哪个命题，且须通过复核。明示文物的句子绝不能据此豁免。
        if (
            familiar
            and not object_claim
            and re.search("台灯|手电筒|想象|假如|假设|比如|假想|今天", words)
        ):
            if not s.get("example_of"):
                s["example_of"] = s["kind"]
            s["kind"] = "对照"
        elif s.get("example_of"):
            s["kind"] = s.pop("example_of")
