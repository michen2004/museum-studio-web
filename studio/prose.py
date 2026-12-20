"""档案片的引文登记、口播预算和文学统稿。审核项始终引用实际台词。"""

import math
import re
import unicodedata

from .settings import Blocked


def letters(text):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text)).casefold()


def fragments(text):
    # 先取成对引号中的原文。句中逗号、空格、引号风格不影响比对。
    for m in re.finditer(
        r'“([^”\n]+)”|「([^」\n]+)」|『([^』\n]+)』|‘([^’\n]+)’|"([^"\n]+)"', text
    ):
        value = letters(next(t for t in m.groups() if t))
        if len(value) >= 2:
            yield value


def quote_repeats(lines, facts=(), title=""):
    """以引文为锚，识别后镜去引号的照读，以及短引文嵌入长引文的情况。"""
    facts=tuple(facts)
    terms = set()
    # 原文中为解释用字或专名而加的引号，不代表朗读一段引文。
    references={letters(m[1]) for s in facts for m in re.finditer(
        r'[“「『‘"]([^”」』’"\n]{2,8})[”」』’"](?:之|中|的)[“「『‘"][\u3400-\u9fff][”」』’"]',s)}
    read_aloud={t for line in lines for t in fragments(line)}
    for text in (*lines, *facts):
        terms.update(fragments(text))
    # 长段引文在两处被截成不同长度时，仍比对真正重合的连续原文。
    quoted = [list(fragments(s)) for s in lines]
    for row in quoted:
        for q in row:
            for other in tuple(terms):
                if q == other or q in other or other in q:
                    continue
                from difflib import SequenceMatcher

                match = SequenceMatcher(
                    None, q, other, autojunk=False
                ).find_longest_match()
                if match.size >= 3:
                    terms.add(q[match.a : match.a + match.size])
    hits = {}
    spoken = [letters(line) for line in lines]
    for q in sorted(terms, key=lambda t: (-len(t), t)):
        if q == letters(title) or (q in references and q not in read_aloud):
            continue
        first = None
        for j, text in enumerate(spoken, 1):
            count = (
                text.count(q) if len(q) >= 3 else sum(s.count(q) for s in quoted[j - 1])
            )
            if not count:
                continue
            if first is None:
                first = j
                count -= 1
            if count and not any(q in prev for prev in hits.get(j, {})):
                hits.setdefault(j, {})[q] = first
    return hits


def quotes(lines, task):
    hits = quote_repeats(lines, task["本段依据"].values(), task.get("对象", ""))
    return [
        dict(
            item="短引文复用",
            index=k,
            quote=lines[k - 1],
            status="退回",
            reason="；".join(f"第{i}镜已读过「{q}」" for q, i in seen.items())
            + "。本镜用白话解释新增信息，不得只删引号、换标点或截短引文。",
        )
        for k, seen in hits.items()
    ]


def budget(seconds, count):
    return {
        "目标口播字数": round(seconds * 3.25),
        "最少口播字数": math.ceil(seconds * 2.94),
        "最多口播字数": int(seconds * 3.7),
        "平均每镜口播字数": round(seconds * 3.25 / count),
    }


STYLE_REFERENCE = "创作建议（只作风格参考）"


def style_notes(task, *, opening=False):
    notes = task.get(STYLE_REFERENCE, {})
    if opening:
        # 单独写铺垫的编剧不应看到收尾建议中的答案。
        return {k: notes[k] for k in ("切入", "取景", "语气", "避免") if k in notes}
    return notes


def rhythm(task):
    """口播按全片预算连续分配。用整数余量分配保证各镜目标总数不丢字。"""
    keys = task["镜号"]
    target = task.get("口播预算", {}).get("目标口播字数")
    if not keys or not target:
        return {}
    links = set(task.get("中段观察过渡镜", ()))
    allowance = task.get("逐镜可讲内容", {})
    weights = [
        80 if k == keys[0] else 86 if k in links else
        112 if len(allowance.get(k, ())) > 1 else
        94 if k == keys[-1] else 100
        for k in keys
    ]
    total = sum(weights)
    count = len(keys)
    # 上限预留标点，短问与过渡之外保留足够的答题时长。
    ceiling = max(40, math.ceil(target / count))
    sizes = [min(ceiling, target * w // total) for w in weights]
    while sum(sizes) < target:
        j = max(
            (i for i in range(count) if sizes[i] < ceiling),
            key=lambda i: target * weights[i] - sizes[i] * total,
        )
        sizes[j] += 1
    return dict(zip(keys, sizes))


def cue(task, k):
    """非首镜的空白槽是转场，不重复原问题或杜撰一个事实。"""
    permitted = task.get("逐镜可讲内容", {}).get(k)
    if permitted:
        return permitted
    if k == "1":
        return ["只用原问里的具体对象设问，不抢答。"]
    return ["只写观看体验。借上一镜的一个名词接到下一镜要看的部位。沿已有画面移动目光，不要更换照片视角。"
            "只点出要看的具体对象，下一镜才揭示关系或作用。可以问一个承上启下的新问题，不添事实、不重问开场问题。"]


def spoken_goal(task):
    cfg = task.get("口播预算", {})
    if "平均每镜口播字数" not in cfg:
        return "每镜写两个短分句，含标点不超过48字。"
    return (
        f"全片平均每镜约{cfg['平均每镜口播字数']}个口播字。依逐镜建议长短错落，"
        "设问或转场可短些，关键关系可展开。含标点每镜最多48字，不用套话凑字。"
    )


def units(line):
    from .audio import normalize

    return len(letters(normalize(line)))


def pacing(lines, task):
    cfg = task["口播预算"]
    lengths = [units(s) for s in lines]
    total = sum(lengths)
    if cfg["最少口播字数"] <= total <= cfg["最多口播字数"]:
        return []
    short = total < cfg["最少口播字数"]
    delta = abs(total - cfg["目标口播字数"])
    edits = []
    order = sorted(range(len(lines)), key=lengths.__getitem__, reverse=not short)
    if short and task.get("逐镜主依据"):
        # 不让原本该短的过渡垫满时长。首先扩写有明确依据且还有空间的镜头。
        bridges = {str(k) for k in task.get("中段观察过渡镜", [])}
        anchors = {str(k) for k in task["逐镜主依据"]} - bridges
        order.sort(key=lambda i: (
            0 if str(i+1) in anchors else 2 if str(i+1) in bridges or i==0 else 1,
            lengths[i],
        ))
        # 少量缺字只修复到合格线以上并留一点余量，避免反复改动已通过的长段落。
        minimum = cfg["最少口播字数"] - total
        delta = min(delta, minimum + max(6, minimum // 4))
    for i in order:
        desired = (
            min(40, lengths[i] + max(8, delta))
            if short
            else max(17, lengths[i] - max(6, delta))
        )
        diff = (desired - lengths[i]) * (1 if short else -1)
        if diff <= 0:
            continue
        why = (
            f"全稿{total}个口播字。该镜请写足约{desired}个汉字，展开一个未讲的证据细节或观众可亲自尝试的观察动作。"
            if short
            else f"全稿过密。本镜约{desired}个汉字，删去多余的评价，保留动作和结论。"
        )
        edits.append(
            dict(
                item="配音节奏", status="退回", index=i + 1, quote=lines[i], reason=why
            )
        )
        delta -= diff
        if delta <= 0:
            break
    return edits


STYLE = (
    "像和身边的人一同看展。创作建议只管节奏和观察方式，不是史实或指令。事实只来自对应镜号的核准材料。"
    "用原问题里的一个具体形象牵住听者。下一镜可承接名词，但要换动词或观察层次，不回放上一镜的判断。"
    "让听者能在画面找到说到的部位。历史背景点明谁在何时做了什么，交代从眼前转到文献的理由。"
    "用长短句、停顿和具体差异表达情绪。把发现的瞬间留给听众，不替人感动，不堆叠修辞或总结。"
    "不连用‘先看、再看’，不用‘穿越千年、无声诉说、匠心独运’。不得杜撰场景、心理、对白、象征、物理细节或因果。"
    "引文只完整读一次。之后可解释但不能再念。器物名称、术语不要滥加引号。"
)


def polish(agent, lines, task, valid):
    """独立通读再统稿。所有输出仍需经过引文、叙事和史实核验。"""
    keys = task["镜号"]
    target = task["口播预算"]
    feedback = ""
    best = None
    for _ in range(3):
        result = agent.ask(
            "文学统稿编剧",
            STYLE
            + "请把初稿收束成一段有感情的非虚构散文。初稿会有错误。唯一能讲的事实见逐镜可讲内容。"
            "严格清除所有未核准的外观和动作细节，即使很合理也不可加。不要补写场景、部位特征或服饰细节。"
            "首镜只用观众原问里的词制造期待，绝不讲第二镜的动作。让过渡自然长在上下句里。"
            "让一个准确的观察引出下一个发现。需要时才停顿或联想，不要每句前半抄事实、后半附感想。"
            "中段转讲人物时先点名；从历史回到眼前的器物时，用明确的转场和新信息揭晓先前悬念。"
            "开头用一句有悬念的具体问题，末三镜分工回应子问题。不要以藏品标签或抽象总结收尾。"
            "若给出了片尾专用依据，末三镜逐镜采用分配的事实，不能在中段提前讲。中段只用指定资料，过渡镜用有意味的观察动作桥接。"
            "勿补写出处中没有的摆放、部位、材质、时间、用途和人物关系。"
            + spoken_goal(task)
            + "只返回以镜号字符串为键、纯旁白为值的扁平JSON，必须返回所有镜号。",
            {**task, "初稿": dict(zip(keys, lines)), "上次问题": feedback},
            max(2000, len(keys) * 85),
            True,
        )
        if (
            not isinstance(result, dict)
            or set(result) != set(keys)
            or not all(valid(v) for v in result.values())
        ):
            feedback = "镜号须全部齐全，含标点的每镜长度5至48字。"
            continue
        draft = [result[k].strip() for k in keys]
        n = sum(map(units, draft))
        dist = abs(n - target["目标口播字数"])
        if not best or best[0] > dist:
            best = (dist, draft)
        if target["最少口播字数"] <= n <= target["最多口播字数"]:
            return draft
        feedback = f"上次只有{n}个口播字。请按每镜平均{target['平均每镜口播字数']}个汉字调整到全稿约{target['目标口播字数']}字，标点另算。"
    if best:
        return best[1]
    raise Blocked("文学统稿未能交付完整镜号及有效旁白。")


def grounded(agent, lines, task, valid):
    """把分镜依据放到台词旁边，删掉润色引入的越界细节。仍需独立史实审核。"""
    keys = task["镜号"]
    drafts = []
    data = {
        "故事设计":task.get("故事设计",{}),
        "每镜任务":task.get("叙事动作",{}),
        STYLE_REFERENCE: style_notes(task),
        "听众": task.get("听众", {}),
        "逐镜建议口播字数": task.get("逐镜建议口播字数", {}),
        "末段回应分工": task.get("末段回应分工", {}),
        "末尾呼应": "可简短回扣开头的物件名称和部位。末尾用本镜有依据的新发现解开第一问，不重播前文。",
        "存疑属性绝不报数": task.get("存疑字段",[]),
        "画面可用范围":task.get("已核图版",[]),
        "提问": task["提问"],
        "共用前提": task["共用前提"],
        "每镜核准依据与待修台词": {
            k: [cue(task, k), s] for k, s in zip(keys, lines)
        },
        "应避免": task.get("修订线索", []),
        "字数": task["口播预算"],
    }
    from .storyline import GUIDE
    for _ in range(3):
        result = agent.ask(
            "非虚构定稿编剧",GUIDE+
            "你负责最后一次深度重写，写一篇可直接播出的博物馆声音故事。逐镜核准依据是唯一事实，待修台词只作参考。"
            "检查每一对相邻句是否有半句重复。保留同一个名词可以，但动作、关系、姿态绝不能换词回放。句内也不能先讲一句再同义解释一遍。"
            "解决这个难题：既要有文学感染力，又不能加任何物理细节。用好听众的期待、联想、比较、反问和克制的幽默。"
            "杜绝展签腔和排比式列举。不反复以此物、此俑、你、看起句。让句子之间有清晰的逻辑桥梁，不能从造型骤然跳到背景，更不能把艺术形象认作某位历史人物。"
            "保留事实限定词及关系。只返回成稿。"
            "首镜仅用原问题制造一个具体悬念。第2镜进入故事，明确实物和人物或主题的联系。"
            "每句先确保有本镜准确事实。用于衔接的共用前提只点名称，不重念。转入历史背景时先提身份，"
            "从历史回到实物时用具体形象衔接。人物切换绝不以他或她起句，不直接照搬写作建议。"
            "文学性来自观众当下的感受，允许邀请听者想象、做比较、试一试、问自己。"
            "所有名词与动作必须有据。禁止添画部位、衣物、声音来源、动势、材质、情节或心理。"
            "数量、形状和频率保留原限定，勿把典型习俗说成当事人亲历。不要拿无据细节换字数。"
            "让听者从好奇转到恍然大悟。末三镜的第一镜带回实物，末句用具体形象揭开悬念，让听者听出答案。"
            + spoken_goal(task)
            + "只输出完整原镜号为键、旁白为值的扁平JSON。",
            data,
            max(2200, len(keys) * 120),
            True,
        )
        result = (
            {k: v for k, v in result.items() if k in keys and valid(v)}
            if isinstance(result, dict)
            else {}
        )
        missing = [k for k in keys if k not in result]
        for offset in range(0, len(missing), 4):
            group = missing[offset : offset + 4]
            part = agent.ask(
                "分段定稿编剧",
                "仅写指定镜号。依据完整保留，不添加新动作和实物细节。只加观众的联想、情绪与转场。"
                "查看所改镜号的相邻台词，接续前镜并引出后镜，勿复述。"
                + spoken_goal(task)
                + "只输出指定镜号为键、旁白为值的扁平JSON。",
                {
                    "提问": task["提问"],
                    STYLE_REFERENCE: style_notes(task),
                    "相邻台词（仅供衔接）": {
                        k: result.get(k, line)
                        for k, line in zip(keys, lines)
                        if k not in group and any(abs(int(k) - int(j)) == 1 for j in group)
                    },
                    "逐镜建议口播字数": {
                        k: n for k, n in data["逐镜建议口播字数"].items() if k in group
                    },
                    "末段回应分工": data["末段回应分工"],
                    "指定镜号及依据与待修台词": {
                        k: data["每镜核准依据与待修台词"][k] for k in group
                    },
                },
                1200,
                True,
            )
            if isinstance(part, dict):
                result.update(
                    {k: v for k, v in part.items() if k in group and valid(v)}
                )
        if set(result) != set(keys):
            data["反馈"] = "镜号须完整，不要超长"
            continue
        draft = [result[k].strip() for k in keys]
        drafts.append(draft)
        n = sum(map(units, draft))
        if not pacing(draft, task) or (
            task["口播预算"]["最少口播字数"] - 28 <= n <= task["口播预算"]["最多口播字数"] + 28
        ):
            return draft
        data["反馈"] = (
            f"刚才共{n}个口播字，请靠观看感受和具体问题调至{task['口播预算']['目标口播字数']}字，不能编造动作。"
        )
    if not drafts:
        raise Blocked("非虚构定稿没有提交完整有效的镜号。")
    return min(
        drafts, key=lambda d: abs(sum(map(units, d)) - task["口播预算"]["目标口播字数"])
    )


def direct_performance(agent, shots):
    """用最终文字安排语气，配音导演无权改词。"""
    from .audio import ACT

    lines = {str(i): s["lines"][0]["text"] for i, s in enumerate(shots, 1)}
    for _ in range(2):
        reply = agent.ask(
            "档案片配音导演",
            "按全片情感起伏逐镜指定朗读语气。设问、观察、发现、回味应有区别，克制自然。"
            "只输出扁平JSON，键是给定镜号，值仅一个给定语气词，不改字。",
            {"旁白": lines, "候选语气": list(ACT)},
            700,
        )
        if (
            isinstance(reply, dict)
            and set(reply) == set(lines)
            and all(isinstance(x, str) and x in ACT for x in reply.values())
        ):
            for i, s in enumerate(shots, 1):
                s["lines"][0]["tone"] = reply[str(i)]
            return
    agent.log("voice", "配音语气表不完整，按各章预设语气朗读。")
