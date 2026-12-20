"""档案片按整部编排。写作、复读检查及替换后复审使用同一组核准事实。"""

import math
import re
from difflib import SequenceMatcher

from . import beats, continuity, prose
from .relations import LINE_MAX, RULES
from .settings import Blocked


def clean(s):
    return re.sub(r"[\W_]", "", s)


def grams(s, n=2):
    s = clean(s)
    return [s[i : i + n] for i in range(len(s) - n + 1)]


def similarity(a, b):
    a, b = clean(a), clean(b)
    left, right = set(grams(a)), set(grams(b))
    return max(
        2 * len(left & right) / max(1, len(left) + len(right)),
        SequenceMatcher(None, a, b, autojunk=False).ratio(),
    )


def overlaps(lines):
    pairs = []
    for j, b in enumerate(lines):
        for i, a in enumerate(lines[:j]):
            score = similarity(a, b)
            if (
                clean(a) == clean(b)
                or score >= 0.68
                or (len(clean(b)) >= 8 and clean(b) in clean(a))
            ):
                pairs.append([i + 1, j + 1, round(score, 4)])
    return pairs


def valid_line(s):
    return (
        isinstance(s, str)
        and 5 <= len(s.strip()) <= LINE_MAX
        and re.search("[一-鿿]", s)
        and not re.search(r"[a-zA-Z]\d|[{}\[\]\n]", s)
    )


def unpack(result, keys):
    if (
        not isinstance(result, dict)
        or set(result) != set(keys)
        or not all(valid_line(result[k]) for k in keys)
    ):
        return []
    return [result[k].strip() for k in keys]


def writing_context(direction, question, allowed):
    """只传创作建议和本题有效编号。原画像、评分及参考答案不能作为史实输入。"""
    brief = direction.get("creative_brief")
    notes = {}
    if isinstance(brief, dict):
        for key, label in (
            ("hook", "切入"),
            ("arc", "转折"),
            ("visual", "取景"),
            ("voice", "语气"),
            ("ending", "余韵"),
            ("avoid", "避免"),
        ):
            value = brief.get(key)
            if isinstance(value, str) and value.strip():
                notes[label] = " ".join(value.split())[:160]
    context = {prose.STYLE_REFERENCE: notes} if notes else {}
    topic = direction.get("selected_topic")
    if not isinstance(topic, dict) or topic.get("question") != question:
        return context
    refs = topic.get("evidence")
    if isinstance(refs, list) and refs and all(
        isinstance(k, str) and k in allowed for k in refs
    ):
        context["本题核心编号"] = list(dict.fromkeys(refs))
    return context


def brief(pack, d, seconds):
    approved = {x["id"]: x["claim"] for x in pack["approved"]}
    scope = list(dict.fromkeys(pack.get("scope", {}).get("ids", []))) or list(approved)
    ids = [k for k in scope if k in approved]
    cross = pack.get("knowledge", {}).get("admission", {}).get("cross", {})
    from .corroborate import grade

    strong = [k for k in ids if grade(cross.get(k, [])) == "完整支持"]
    # 保留开场，并使核心事实足够时每镜有自己的依据，减少为凑镜数而改述同一件事。
    count = min(math.ceil(seconds / 8.7), max(math.ceil(seconds / 12), len(ids) + 1))
    return {
        "对象": pack["title"],
        "提问": d["intent"],
        "预登记必答": [
            {"问题": row["ask"], "相关依据": list(dict.fromkeys(row["ids"]))}
            for row in d.get("required") or []
            if isinstance(row, dict) and isinstance(row.get("ask"), str)
            and isinstance(row.get("ids"), list) and row["ids"]
            and all(isinstance(k, str) and k in ids for k in row["ids"])
        ],
        "讲解深度": d["depth"],
        "主视角": d.get("angle", "自动"),
        "辅视角": d.get("secondary", "自动"),
        "优先采用的多源编号": strong,
        "仅部分得到旁证的编号": [
            k for k in ids if grade(cross.get(k, [])) == "部分支持"
        ],
        "片长秒": seconds,
        "本段依据": {k: approved[k] for k in ids},
        "镜号": [str(i + 1) for i in range(count)],
        **writing_context(d, d["intent"], ids),
    }


def reserve_answers(agent, task):
    """只重排已有核准编号。模型做内容选择，程序保证三个位置与问题覆盖。"""
    facts, keys = task["本段依据"], task["镜号"]
    points = list(task["要点"].values())
    groups = [set(p["相关依据"]) & facts.keys() for p in points]
    if len(keys) < 5 or len(facts) < 4 or not all(groups):
        raise Blocked("可分配的独立依据不足，无法同时保留中段及三镜答案。")
    valid = set(facts)
    report = task["分配记录"] = {"补审": []}
    proposed = [[], [], []]
    for _ in range(3):
        raw = agent.ask(
            "片尾证据编排编剧",
            "只选择结尾首次揭晓的三组具体证据，每个子问题至少命中一条。清单可在同组，关系和结果留最后。"
            "只用可选编号，不能重复或用完。只返回三个键1、2、3，值为非空字符串数组，无解释。",
            {
                "提问": task["提问"],
                "要点": task["要点"],
                "可选编号": facts,
                "选题核心编号": task.get("本题核心编号", []),
                "上次校验": report["补审"][-1:],
            },
            650,
        )
        raw = raw if isinstance(raw, dict) else {}
        draft = [raw.get(k, raw.get(n, [])) for k, n in zip("123", keys[-3:])]
        claimed = set()
        issues = []
        clean_groups = []
        for j, group in enumerate(draft):
            if isinstance(group, str):
                group = re.split(r"[\s,，、]+", group.strip())
            ids = []
            for k in group if isinstance(group, list) else []:
                if (
                    not isinstance(k, str)
                    or k.strip() not in valid
                    or k.strip() in claimed
                ):
                    issues.append("排除重复或无效编号")
                    continue
                ids.append(k.strip())
                claimed.add(k.strip())
            if not ids:
                issues.append(f"第{j + 1}组缺编号")
            clean_groups.append(ids)
        if len(claimed) >= len(facts):
            issues.append("须留出中段")
        if any(len(row) > 3 for row in clean_groups) or len(claimed) > max(
            5, len(facts) // 2
        ):
            issues.append("每组至多三条，多留中段细节")
        for i, g in enumerate(groups):
            if not g & claimed:
                issues.append(f"未覆盖问题{i + 1}")
        if not issues:
            proposed = clean_groups
            report["方式"] = "模型分配"
            break
        report["补审"].append(list(dict.fromkeys(issues)))
        for dst, src in zip(proposed, clean_groups):
            dst.extend(k for k in src if k not in dst)
    else:
        # 最多四个问题，以覆盖位图求最少且最契合的答案集合。优先保留模型有效建议。
        hints = set(k for row in proposed for k in row)
        rank = {}
        masks = {}
        for k, text in facts.items():
            masks[k] = sum(1 << i for i, g in enumerate(groups) if k in g)
            rank[k] = (
                (k in hints) * 3
                + sum(
                    similarity(p["问题"], text)
                    for p, g in zip(points, groups)
                    if k in g
                )
                + min(len(text), 48) / 200
            )
        dp = {0: ()}

        def cost(ids):
            return (len(ids), -sum(rank[k] for k in ids))

        for k in facts:
            for bits, previous in list(dp.items()):
                new = bits | masks[k]
                option = (*previous, k)
                if new not in dp or cost(option) < cost(dp[new]):
                    dp[new] = option
        chosen = list(dp[(1 << len(groups)) - 1])
        if len(chosen) >= len(facts):
            raise Blocked("片尾需要全部核准事实，中段没有独立证据。")
        for k in sorted(facts, key=rank.get, reverse=True):
            if len(chosen) >= min(len(facts) - 1, max(3, min(5, len(hints)))):
                break
            if k not in chosen:
                chosen.append(k)
        repaired = [[], [], []]
        for k in chosen:
            pos = next((i for i, row in enumerate(proposed) if k in row), None)
            if pos is None:
                pos = min(range(3), key=lambda i: len(repaired[i]))
            repaired[pos].append(k)
        for row in repaired:
            if not row:
                row.append(max(repaired, key=len).pop())
        while max(map(len, repaired)) > 3:
            min(repaired, key=len).append(max(repaired, key=len).pop())
        proposed = repaired
        report["方式"] = "程序补齐"
    # 多个子问题共同依赖的关系宜作铺垫，只在各问仍有独立证据时提前。
    anchors = []
    for row in proposed:
        for k in row.copy():
            other = {v for part in proposed for v in part} - {k}
            if (
                len(row) > 1
                and sum(k in g for g in groups) > 1
                and all(g & other for g in groups)
            ):
                anchors.append(k)
                row.remove(k)
    report["共用前提"] = anchors
    used = [k for row in proposed for k in row]
    if (
        not all(proposed)
        or len(used) != len(set(used))
        or not set(used) < valid
        or not all(g.intersection(used) for g in groups)
    ):
        raise Blocked("未通过片尾证据覆盖检查。")
    rest = {k: v for k, v in facts.items() if k not in used}
    if "片长秒" in task:
        # 一镜只需一条独立事实。镜数下限由口播容量决定；余下过渡分散在中段。
        floor = math.ceil(task["口播预算"]["目标口播字数"] / 34)
        count = min(
            len(keys),
            max(
                floor,
                min(len(rest) + 4, math.ceil(task["片长秒"] / 9.6))
                - min(task.get("重编次数", 0), 1),
            ),
        )
        report["原镜数"] = len(keys)
        keys = task["镜号"] = keys[:count]
        task["口播预算"] = prose.budget(task["片长秒"], count)
    slots = keys[1:-3]
    raw = agent.ask(
        "中段证据编排编剧",
        "先用共用前提指出身份，再集中交代时代背景。随后回到实物，按同一个方向观察。最引人好奇的动作紧接在身份之后。"
        '仅输出 {"order":["实际编号",...]}，不要重复编号。',
        {"问题": task["提问"], "可用编号": rest, "共用前提": anchors,
         "偏好": prose.style_notes(task, opening=True)},
        900,
    )
    order = raw.get("order") if isinstance(raw, dict) else None
    order = order if isinstance(order, list) else []
    order = list(
        dict.fromkeys(
            [k for k in order if isinstance(k, str) and k in rest] + list(rest)
        )
    )
    for k in reversed(anchors):
        order.remove(k)
        order.insert(0, k)
    if task.get("重编次数") and len(order) > len(anchors) + 2:
        # 调整背景与细节的先后。模型负责辨别叙事段落，元素仍来自中段材料。
        suggestion = agent.ask(
            "结构调整编剧",
            "上次转场或史实未过审。保留共用前提开场，把时代背景集中放在早段，再从一个具体转场回到实物，循序深入到末尾。"
            '同类集中，不破坏时间先后。只返回 {"order":["实际编号",...]}。',
            {"上次问题": task.get("修订线索", []), "材料": rest, "前提": anchors},
            900,
        )
        ids = suggestion.get("order") if isinstance(suggestion, dict) else None
        if isinstance(ids, list):
            order = list(
                dict.fromkeys(
                    anchors
                    + [k for k in ids if isinstance(k, str) and k in rest]
                    + order
                )
            )
    middle = {
        slots[
            round(i * (len(slots) - 1) / max(1, len(order) - 1))
            if len(order) < len(slots)
            else i
        ]: k
        for i, k in enumerate(order[: len(slots)])
    }
    task["片尾专用依据"] = dict(zip(keys[-3:], proposed))
    report["分镜"] = task["片尾专用依据"]
    report["各问命中"] = [sorted(g.intersection(used)) for g in groups]
    task["中段只可用"] = rest
    task["中段观察过渡镜"] = [k for k in slots if k not in middle]
    return {**middle, **{k: v[0] for k, v in task["片尾专用依据"].items()}}


def allocate(agent, task):
    facts = task["本段依据"]
    slots = task["镜号"][1:]
    if "口播预算" in task:
        return reserve_answers(agent, task)
    if len(facts) < len(slots):
        return {}
    for _ in range(3):
        result = agent.ask(
            "证据编排编剧",
            "第1镜已留给观众问题。请把其余镜头的核心依据各安排一次，遵循观看次序与事件先后。"
            "为最后三镜预留最能直接回答各子问题的不同依据。不能把关键回答放在中间再于片尾复读。"
            "记录首尾时间的依据应该与时间信息放在一起。"
            '只输出 {"order":["实际编号",...]}。每个编号最多一次，总数必须等于指定数量。',
            {
                "提问": task["提问"],
                "子问题": task["要点"],
                "依据": facts,
                "指定数量": len(slots),
            },
            800,
        )
        order = result.get("order") if isinstance(result, dict) else None
        if (
            isinstance(order, list)
            and len(order) == len(slots)
            and all(isinstance(k, str) and k in facts for k in order)
            and len(set(order)) == len(slots)
            and all(
                set(p["相关依据"]).intersection(order[-3:])
                for p in task["要点"].values()
            )
        ):
            return dict(zip(slots, order))
    # 仅放弃自动预分配，成稿仍按实际语义逐镜编目并审查。
    return {}


def first_pass(agent, data, feedback=""):
    return agent.ask(
        "档案片旁白编剧",
        RULES
        + prose.STYLE
        + "一次写完整部中文档案片，先在心中把命题拆成不重复的细节，依序给每一镜分配唯一信息任务，再输出旁白。"
        "开头提出观众真正想解开的疑问，中段逐次推进，末段综合前文给出回答。不要开篇列完答案再逐项复述。"
        "每镜只承担一个新观察、新关系或新的观看任务。同一事实即使换词也不可重讲。需要回扣时必须补充不同证据。"
        "资料稀少时可邀请观众数一数、对比、寻找局部，禁止把观看引导说成历史动机，不能虚构用途、象征和因果。"
        "多源编号优先。只采用给出的依据，不扩充缺失事实，不写镜头指令、编号和注释。"
        "明确人物切换、引语说话人和动作对象，跨镜不用他或她起句。要有观察次序和过渡，分清史料记载与推断。"
        "若有逐镜主依据，严格按分配的编号写作，不能将同一命题换词放在两镜。第1镜用一句完整问句带出问题，"
        "开场只用观众原问题中的人物与事实，绝不增加会面、召见、对话场景、具体时间地点。不要在首镜插入观察步骤、答案、数量或形制描述。第2镜开始观察。"
        "倒推安排。先将几个核心答案各留给末三镜中的一镜，直到末三镜才第一次讲清决定性行动和回应。"
        "前中段依序铺开实物细节、证据位置、背景与前因，不能提前说完结尾。"
        "末三镜每镜新增一项不同的信息，合在一起回答原问题。最后一镜完成最终关系，禁止再将前两句复述一遍。"
        "引文不完整则用白话，不能靠片语推出事件。不要将作器的事实延伸为未提到的祭祀行为。"
        "旁证不足的限定只按主馆核准陈述讲。避免重复起句和空泛评价。"
        "口语化，长短交替。按口播预算，通常每镜约30个汉字，关键关系可用两小句，含标点最多48字。尽量用白话。"
        "涉及古文只在重要位置完整引用一句，随即解释。忌直接照搬生僻名物列表，列举时选择有据的代表。"
        "仅输出一个扁平JSON对象，键为所列镜号字符串，值为纯中文旁白。"
        "必须且仅包含这些键：" + "、".join(data["镜号"]),
        {**data, "修订要求": feedback},
        2200,
        True,
    )


def _transition_notes(data, keys):
    """空镜的分工只描述观看体验，防止为了接满时长给实物添加结构或经历。"""
    gaps = set(data.get("中段观察过渡镜", ()))
    runs = []
    for i, key in enumerate(keys):
        if key in gaps:
            if not i or keys[i - 1] not in gaps:
                runs.append([])
            runs[-1].append(key)
    directions = (
        "从前镜已证细节转到第一眼的直觉，不复述数字或形制。",
        "说出这一眼最吸引人的地方，以观者感受承接，保留疑问。",
        "把注意力从局部转到整体，交代观看尺度改变后的感受。",
        "让先前的印象与眼下的印象相对照，不补出物理连接或成因。",
        "点出尚未解释的矛盾，不替古人揣测用途或意图。",
        "提出一种看法的局限，只用前文已证细节作对照。",
        "把前文的疑惑缩到一个已点明的局部，不再重复开场问句。",
        "接住下镜即将说明的对象，停在未揭晓的细节上。",
    )
    return {
        key: directions[round(index * (len(directions) - 1) / (len(run) - 1))]
        for run in runs if len(run) > 1
        for index, key in enumerate(run)
    }


def compose_lines(agent, data):
    if data.get("片尾专用依据"):
        head, tail = data["镜号"][:-3], data["镜号"][-3:]
        # 只发送前段需要的字段。完整创作建议、结构主编的转折和收尾记录可能泄露片尾答案。
        prefix = {
            **{
                k: data[k] for k in (
                    "对象", "提问", "讲解深度", "主视角", "辅视角", "片长秒", "听众",
                    "已核图版", "存疑字段", "声音写作", "共用前提", "中段观察过渡镜",
                ) if k in data
            },
            prose.STYLE_REFERENCE: prose.style_notes(data, opening=True),
            "逐镜建议口播字数": {
                k: v for k, v in data.get("逐镜建议口播字数", {}).items() if k in head
            },
            "镜号": head,
            "逐镜可讲内容": {
                k: v for k, v in data.get("逐镜可讲内容", {}).items() if k in head
            },
            "本段依据": data["中段只可用"],
            "连续过渡的任务": _transition_notes(data, head),
            "叙事动作": {k: v for k, v in data.get("叙事动作",{}).items() if k in head},
            "逐镜主依据": {k: v for k, v in data["逐镜主依据"].items() if k in head},
        }

        def write(role, prompt, section):
            feedback = ""
            for _ in range(3):
                raw = agent.ask(
                        role,
                        RULES
                        + prose.STYLE
                        + "叙事动作只是写法建议，遇到未获对应依据支持的部位关系、连接、成因或历史结局必须舍弃。"
                        "写观察路线要说清是视线在走，不能把视线方向写成器物运动。把主观感受与实物属性分开，"
                        "不得从观感推断连接或结构。连续的过渡镜各承担不同任务，不要连续使用观看指令。"
                        + prompt
                        + prose.spoken_goal(data)
                        + "只输出指定镜号为键、旁白为值的扁平JSON。",
                        {**section, "格式反馈": feedback} if feedback else section,
                        max(1000, 110 * len(section["镜号"])),
                        True,
                )
                lines = unpack(raw, section["镜号"])
                if lines:
                    return lines
                invalid = [
                    k for k in section["镜号"]
                    if not isinstance(raw, dict) or not valid_line(raw.get(k))
                ]
                feedback = "必须完整返回指定镜号，禁止增删镜号。每镜5至48字，不出现证据编号。"
                if invalid:
                    feedback += "上次遗漏或不合格的镜号：" + "、".join(invalid)
            raise Blocked(f"{role}没有返回完整分镜。")

        intro = write(
            "开场与中段编剧",
            "只写开场和中段，结尾另写。首镜用原问题中的具象细节设问。其余镜严格按逐镜主依据，"
            "每个编号只说一次。观察过渡镜承接前一镜的主体，引出后镜的新细节，不陈述已说过的事实。"
            "先交代是谁、是何物，再展开动作或历史。用一个动作牵出一个细节，不能只报标签或要求记住线索。"
            "材料未说的位置、形状、用途、人物关系、仪式和数量均不可推断。不可猜测后文答案。",
            prefix,
        )
        if data.get("故事分镜优化"):
            from .diction import notes

            data["全片文风提醒"] = notes(intro)
        lines = intro + write(
            "收束编剧",
            "只写末三镜，每镜用对应的片尾专用依据揭晓一个新答案。三镜连读能回应所有原问题，"
            "按预登记的问题和证据分工，把各项直接关系分写在对应镜头。不要把同一结论在每句开头再念一次。"
            "全片文风提醒中指出的高频句式，后文要换一种讲法，保留必要的专名和限定。"
            "以新关系连起前文的形象。切勿逐项回放前文。保留指定原镜号。",
            {**data, "镜号": tail, "已讲": intro},
        )
        if data.get("故事分镜优化"):
            data["全片文风提醒"] = notes(lines)
        return lines
    feedback = ""
    for _ in range(3):
        raw = first_pass(agent, data, feedback)
        lines = unpack(raw, data["镜号"])
        if lines:
            if data.get("故事分镜优化"):
                from .diction import notes

                data["全片文风提醒"] = notes(lines)
            return lines
        feedback = "全部镜号逐条写齐，每镜5至48字，一个键只对应一个字符串。"
    raise Blocked("编剧未能返回完整分镜，停止出片。")


def editorial(agent, lines, available, task=None, *, findings=None, flagged_pairs=None):
    candidates = overlaps(lines)
    indexed = {str(i + 1): line for i, line in enumerate(lines)}
    marked = {
        j: [i, "文字高度重合"]
        for i, j, v in candidates
        if v >= 0.86 or clean(lines[j - 1]) in clean(lines[i - 1])
    }
    feedback = ""
    for _ in range(4):
        response = agent.ask(
            "旁白信息增量审稿员",
            "检查全片。只找后镜没有新增信息、换词重复前镜相同事实的情况。逐个比较事实，不能仅凭主语相同就判重复。"
            "开头设问后文解答，叙事递进、对照和最后用新关系概括答案不算复读。"
            "逐对判断，若后句将两项内容联系起来回答原问题，或给出了具体结果或新依据，不能只因某部分重合就退回。"
            '只返回JSON对象，格式 {"pairs":[[前镜号,后镜号,"重复的信息"]]}，无重复返回 {"pairs":[]}。镜号用整数，前镜号必须小于后镜号。不要改写。',
            {
                "台词": indexed,
                "近似候选": candidates,
                "补审要求": feedback,
                "原问题": (task or {}).get("提问", ""),
            },
            950,
        )
        feedback = "只允许一个键pairs。每个元素都是包含两个不同整数和理由的数组，较小镜号在前。完全无重述返回空数组。"
        pairs = response.get("pairs") if isinstance(response, dict) else None
        if not isinstance(pairs, list):
            continue
        if all(
            isinstance(x, list)
            and len(x) == 3
            and str(x[0]) in indexed
            and str(x[1]) in indexed
            and int(x[0]) < int(x[1])
            and isinstance(x[2], str)
            and x[2].strip()
            for x in pairs
        ):
            for i, j, reason in pairs:
                marked[int(j)] = [int(i), reason]
            break
    else:
        raise Blocked("未取得可检查的复读审稿结论。")
    if not marked:
        return {}
    if findings is not None:
        # 先保留能回答问题的末段，优先改写提前泄露结局的句子。
        for j, (i, reason) in sorted(marked.items()):
            if (
                task
                and task.get("片尾专用依据")
                and similarity(lines[i - 1], lines[j - 1]) < 0.86
            ):
                # 相邻对另有逐对审稿。远隔多镜时核实确实重讲同一信息，而非把呼应当作复述。
                if j == i + 1 and flagged_pairs is not None:
                    flagged_pairs.add(j)
                    continue
                state, reason = beats.confirm(
                    agent, lines[i - 1], lines[j - 1], distant=True
                )
                if state == "新增":
                    continue
            target = i if j > len(lines) - 3 and i <= len(lines) - 3 else j
            other = j if target == i else i
            findings.append(
                dict(
                    item="同义复述",
                    status="退回",
                    index=target,
                    quote=indexed[str(target)],
                    reason=f"与第{other}镜重复：{reason}。保留第{other}镜的内容，当前镜换为未提及的具体细节或衔接问题。",
                )
            )
        return {}
    edits = {}
    for j, (i, reason) in sorted(marked.items()):
        others = [s for k, s in indexed.items() if k != str(j)]
        # 优先考虑还没被别的镜头表达的证据。逐镜生成多个候选，拒绝照抄。
        ranked = sorted(
            available, key=lambda k: max(similarity(available[k], s) for s in others)
        )
        options = []
        for _ in range(2):
            result = agent.ask(
                "旁白修订编剧",
                "改写一处重复旁白。给出三种不同的全新表达，必须换信息点，避免只是换词。首选未提及的细节，其次是具体观察问题。"
                "与相邻镜无缝衔接，不得改变其他句的先行词。收尾处须回答提问，可综合前文。"
                '不得增加证据外的事实或动机，不使用引文以外的因果。只输出 {"a":"一句话","b":"一句话","c":"一句话"}，每镜5至48字。',
                {
                    "位置": j,
                    "原问题": (task or {}).get("提问", ""),
                    "前后两镜": {
                        k: s for k, s in indexed.items() if abs(int(k) - j) <= 2
                    },
                    "原句": indexed[str(j)],
                    "退回原因": reason,
                    "已保留": others,
                    "可核查事实": {k: available[k] for k in ranked},
                },
                600,
                True,
            )
            for value in result.values():
                if valid_line(value) and clean(value) != clean(indexed[str(j)]):
                    score = max(similarity(value, s) for s in others)
                    if score < 0.68 and all(
                        clean(value) not in clean(s) for s in others
                    ):
                        options.append((score, value))
            if options:
                break
        if not options:
            raise Blocked("重复句未能改写成独立信息，需要重拟全稿。")
        value = min(options)[1]
        edits[j] = dict(previous=i, reason=reason, line=value)
        indexed[str(j)] = value
    return edits


def refine(agent, lines, available, limit=5, *, task=None, record=None):
    # Agents 实例只属于当前制片任务。缓存只保存已按原话定位的相邻审稿和片尾回应，
    # 全片叙事、全片复读、史实和证据关联审核仍逐轮重新运行。
    memo = getattr(agent, "__dict__", {}).setdefault("_narrative_reviews", {})
    revision_state = None
    if task and task.get("逐镜主依据") and (task.get("已核图版") or task.get("故事分镜优化")):
        from .revisions import writing_round

        revision_state = memo.setdefault("revision_state", {})
        task = writing_round(revision_state, task, lines)
    history = []
    for turn in range(limit + 1):
        checks = []
        flagged_pairs = set()
        edits = editorial(
            agent,
            lines,
            available,
            task,
            findings=checks if task else None,
            flagged_pairs=flagged_pairs,
        )
        if task:
            from .view_promises import check as check_views
            checks.extend(check_views(lines, task.get("已核图版")))
            checks.extend(prose.quotes(lines, task))
            checks.extend(continuity.review(agent, lines, task, tail_cache=memo.setdefault("ending", {})))
            if "口播预算" in task:
                checks.extend(beats.echoed_statements(lines, task))
                adjacent = beats.adjacent(
                    agent, lines, task, flagged_pairs, cache=memo.setdefault("adjacent", {})
                )
                checks.extend(adjacent)
                reused = sum(item["reused"] for item in adjacent)
                if reused:
                    agent.log("review", f"相邻逐对审稿 · 原句及审核上下文未变 {reused} 对，重新审读 {len(adjacent)-reused} 对")
                checks.extend(prose.pacing(lines, task))
                if task.get("故事分镜优化"):
                    from .diction import flags

                    checks.extend(flags(lines))
            elif sum(len(clean(s)) for s in lines) > task["片长秒"] * 3.45:
                for i in sorted(range(len(lines)), key=lambda i: -len(lines[i]))[:4]:
                    checks.append(
                        dict(
                            item="配音节奏",
                            status="退回",
                            index=i + 1,
                            quote=lines[i],
                            reason="全片语速过快，请保留主语、关键动作和回答，压缩至22字以内。",
                        )
                    )
            if turn==limit and any(x["status"]=="退回" for x in checks):
                history.append({"lines":list(lines),"edits":{},"checks":checks})
                if record:
                    record(history)
                break
            edits = continuity.repair(agent, lines, task, checks, valid_line, history)
        history.append({"lines": list(lines), "edits": edits, "checks": checks})
        if record:
            record(history)
        if not edits:
            if revision_state is not None:
                revision_state["last"] = list(lines)
            return lines, history
        if turn == limit:
            break
        for key, row in edits.items():
            lines[key - 1] = row["line"]
        kind = "全片叙事审查" if checks else "旁白信息增量检查"
        agent.log("review", f"{kind} · 重写 {len(edits)} 镜，再检查全片")
    raise Blocked("旁白重复或叙事问题超过局部修订次数。")
