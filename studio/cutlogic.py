"""在已写好的旁白上寻找切点。保留引语与每次试验的条件和结论。"""

import re

_STATE = re.compile(
    r"正对(?:着|时|画面)?|零度|[一二三四五六七八九两\d]*十[一二三四五六七八九]?度|[0-9]{1,3}(?:度|°)|"
    r"水位(?:低|高|上升|上涨|降低)|低水位|高水位|布价(?:高|低)|布贵|布贱|"
    r"如果|假如|倘若|一旦|要是|换个角度|反过来|相反"
)
_RESULT = re.compile(
    r"^(?:横向|纵向|横着|竖着|短轴|长轴|轮廓|高度|宽度|圆片|圆就|投影|只剩|剩下|"
    r"它就|那么|便会|这时|就能|就会|则|水就|就把|才会|才能|才有|就可以)"
)
_CONTRAST = re.compile(
    r"^(?:当|而|再|把|假设|等到|随着|倾到|转到|转过|倾斜到|到)?"
    r"(?:正对|[一二三四五六七八九两零十\d]+[度°]|水位|低水位|高水位|布价|布贵|布贱|"
    r"如果|假如|倘若|一旦|要是|相反|换个角度|反过来)"
)


_RESTATED_VALUE = re.compile(
    r"^(?:也就是|即为|恰好是|相当于|换算成|算下来是|正好是)(?:原来|原长|原先|原半径|原高度)?的?(?:一半|一条|零|[0-9一二三四五六七八九]+分之|\d+[%％])"
)


def split_values(lines):
    issues = []
    for i, (before, after) in enumerate(zip(lines, lines[1:]), 1):
        if _STATE.search(before) and _RESTATED_VALUE.match(after):
            issues.append(
                f"第{i}、{i + 1}镜把实验条件和换算值拆开了。把角度和该角度对应的值放在同一镜，公式单独讲。不要提前切到下一个条件的画面。"
            )
    return issues


def timing_cost(phrase, following):
    # 公式后给出具体值时，宁可提前换镜，也不让下一个角度的画面抢先出现。
    if _RESTATED_VALUE.match(following):
        return 910
    if phrase[-1] in "。！？…”」』’":
        return 0
    if phrase[-1] in "、：":
        return 220
    if _CONTRAST.match(following):
        return 0
    # 同样是逗号，叙述的换气和实验的换条件不是同一件事。
    clause = re.split(r"[。；！？]", phrase)[-1]
    if clause and _STATE.search(clause):
        if _RESULT.match(following):
            return 620
        if re.search(
            r"(?:度|度时|正对时|的时候|条件下|假如.{0,7}|如果.{0,7})，$", clause
        ):
            return 385
    return 106


_QUANTITY = re.compile(
    r"[零〇一二三四五六七八九十百千万两0-9]+(?:处|组|座|条|件|只|枚|面|对|个|道|块|层|米|厘米|年|度)"
)
_WORDS = re.compile(r"[一-鿿]{2,}")
_SKIP = {
    "照片",
    "看到",
    "看见",
    "这里",
    "这张",
    "那里",
    "只能",
    "可以",
    "一共",
    "它们",
    "不能",
    "现在",
    "眼前",
}


def ending_pairs(shots):
    """结尾数值相同、主语相近的陈述。只提示统稿人，不能代替语义审查。"""
    rows = []
    pairs = []
    start = max(1, len(shots) - 4)
    for i, shot in enumerate(shots[start - 1 :], start):
        words = "".join(t["text"] for t in shot["lines"] if t["speaker"] == "旁白")
        for sentence in re.split(r"(?<=[。？！])", words):
            if "？" in sentence or "?" in sentence:
                continue
            quantities = set(_QUANTITY.findall(sentence))
            if not quantities:
                continue
            chunks = _WORDS.findall(_QUANTITY.sub(" ", sentence))
            tokens = {v[p : p + 2] for v in chunks for p in range(len(v) - 1)} - _SKIP
            for j, qs, prev, ids in rows:
                if (
                    j != i
                    and qs == quantities
                    and prev & tokens
                    and ids & set(shot["evidence"])
                ):
                    pairs.append(
                        {
                            "镜号": [j, i],
                            "重复量": sorted(qs),
                            "相同词": sorted(prev & tokens)[:4],
                        }
                    )
            rows.append((i, quantities, tokens, set(shot["evidence"])))
    return pairs
