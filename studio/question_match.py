"""直答题的确定性优先级。非同题只允许在等证据的前三名里换序。"""

import re

_PUNCTUATION = str.maketrans("，。！？；：", ",.!?;:")
_ASK = re.compile(
    r"谁|哪|几(?:个|处|年|时|行|件|位|次|种|条)|多少|何(?:时|年|地|处|人|以|种)|"
    r"为何|什么|如何|怎么|怎样|是否|能否|有没有|吗"
)
_PARALLEL = re.compile(
    r"(?:除了.{1,28}|除.{1,24}以?外)(?:还|另有|又)|既.{1,24}又|一边.{1,24}一边|又.{1,24}又|"
    r"分别|各自|两方面|几种|不同.{0,6}作用|(?:哪些|哪几个).{0,6}(?:阶段|作用|功能|环节|方面|节点|用途|效果)|"
    r"(?:如何|怎样|怎么|能否|为何).{1,12}(?:和|与|、|以及|又).{1,12}|"
    r"从.{1,20}到.{1,20}(?:哪些|几次|经历|历经|时间|过程|阶段)"
)


def canonical(text):
    # 不改变字母大小写、数字、单位或词序。只去末尾语气标点，问号之后的补问保留。
    return re.sub(r"\s+", "", text.translate(_PUNCTUATION)).rstrip("?.!")


def multiple(text):
    if re.search(
        r"只(?:问|看|说|讲|想|关心|需要)|仅|不想|别讲|不讲|不用|无需|不要|不考虑|不关心",
        text,
    ):
        return False
    if _PARALLEL.search(text):
        return True
    return sum(bool(_ASK.search(p)) for p in re.split(r"[，,。；;？?！!]", text)) >= 2


def _count(t):
    parts = t.get("required") or []
    if not parts or any(
        not isinstance(p, dict)
        or not isinstance(p.get("ask"), str)
        or not p["ask"].strip()
        or not isinstance(p.get("ids"), list)
        or not p["ids"]
        or any(not isinstance(i, str) for i in p["ids"])
        for p in parts
    ):
        return 0
    if {i for p in parts for i in p["ids"]} != set(t["evidence"]):
        return 0
    return len({canonical(p["ask"]) for p in parts if canonical(p["ask"])})


def prioritize(question, nearest, candidates, *, subject=""):
    """返回原始候选及显式优先级记录，保留所有语义分数，不将相似题当作证据。"""
    before = [t["topic_id"] for t in nearest]
    result = nearest
    rule = "full-only"
    q = canonical(question)
    exact = [t for t in candidates if q and canonical(t["question"]) == q]
    if not exact and subject:
        # 允许用户先报已核准的本件全名，再原样提出题目。禁止只凭别名、题干子串或半截长问触发。
        name = canonical(subject)
        prefixes = tuple(
            a + b for a in (name, "《" + name + "》") for b in (",", ":", "。", ".")
        )
        for prefix in prefixes:
            if name and q.startswith(prefix):
                exact = [
                    t
                    for t in candidates
                    if canonical(t["question"]) == q[len(prefix) :]
                ]
                break
    if nearest and len(exact) == 1:
        match = exact[0]
        result = ([match] + [t for t in nearest if t["topic_id"] != match["topic_id"]])[
            : len(nearest)
        ]
        rule = "exact-title"
    elif nearest and not exact and multiple(question) and _count(nearest[0]) == 1:
        lead = set(nearest[0]["evidence"])
        for i, t in enumerate(nearest[1:], 1):
            if lead == set(t["evidence"]) and _count(t) > 1:
                result = [t, *nearest[:i], *nearest[i + 1 :]]
                rule = "multi-same-evidence"
                break
    return result, {
        "policy": "title-or-same-evidence-v1",
        "rule": rule,
        "before": before,
        "after": [t["topic_id"] for t in result],
    }
