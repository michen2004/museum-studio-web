"""只听口播，不用画面、批注或编辑理由替听众补全原句。退回给编剧，不改已审台词。"""

import re
from bisect import bisect_right

from .diction import QUOTED


def guidance(claims):
    from .claim_limits import guidance as limit

    note = (
        "直接讲答案，别先宣布要回答或总结。首尾呼应的日常物件要先说出名字，"
        "删去开场比喻时同步检查结尾。邀请观众尝试时，分清拿在手里的物件和观察的部位。"
    )
    if any("正交投影" in claim for claim in claims.values()):
        note += (
            "若解释正交投影，可以说投影线垂直于投影面。只说彼此平行不能区分正投影和斜投影。"
            "实验中明确哪一个方向保持不变，别把纵向缩短说成宽度缩短。"
        )
    note += limit(claims)
    if _lamp(claims):
        note += (
            "从跪坐持灯的造型与活动灯罩、右臂的不同作用起笔。直接看本件，不要借台灯、纸片或其他器具解释机制。"
            "不要描述点火、实验放烟或把物品放到火上。不要编造灯罩实际开合动作、缝隙或烟道截面。"
            "区分燃烧产生的灰尘、沿右臂进入和在体内沉积，别把沉积说成消除。"
        )
    return note


def _lamp(claims):
    return any("灯罩" in c and "照明方向" in c for c in claims.values())


_INTRO = re.compile(
    r"(?:^|[。？！；\n])\s*(?:所以[，,]?)?"
    r"(?P<tag>(?:现在|最后|这里)?(?:直接回答(?:你的问题|这个问题)?|答案如下|回答如下|"
    r"这里要说准|直接说|综上所述|总结一下|回到用户的问题|结论如下))[，,：:]"
)
_PART = re.compile(
    r"(?:拿(?:起|来|出)?|端起|举起|握住|找来)(?:了)?一(?:只|个|把)"
    r"(?:圆|玻璃|纸|瓷|木|白|茶|小|大|水){0,3}(?:杯口|碗口|瓶口|壶口|盘沿|杯沿|碗沿)(?=[，,；。！？]|$)"
)
# 只审查日常类比的回指。展品、人物和现场指示（“看这只碗”）另由史审判断。
_RECALL = re.compile(
    r"(?:刚才|先前|起初|开头|方才|前面|一开始)?(?:的)?那(?:一)?[只个枚张把块盏面支根顶颗片]"
    r"[^。；，！？、\n□]{0,8}?(?P<prop>硬币|圆片|纸片|纸板|白纸|卡片|手电筒?|台灯|"
    r"钥匙|尺子|绳子|筷子|勺子|镜子|铅笔|雨伞|乒乓球|玻璃球|杯|碗)"
)
_PARALLEL = re.compile(
    r"平行(?:的)?(?:光线?|射线|投影线|视线)|(?:光线|射线|投影线|视线)(?:是)?(?:彼此|相互|互相)?平行"
)
_WIDTH = re.compile(
    r"(?:横向(?:半径|直径|长度|宽度)?|左右(?:两侧|方向)?|宽度?)"
    r"(?:也|都|就|会|跟着|逐渐|慢慢|一起|正在){0,4}(?:缩(?:短|小|成|到)|变(?:窄|短|小|长|宽|化)?|改变|减小)"
)
_ABILITY = re.compile(
    r"(?P<noun>[\u4e00-\u9fff]{2,8}?)(?:可|能够|可以|能)(?:同时)?"
    r"(?P<verb>调节|控制|改变|调控|调整)(?P<a>[\u4e00-\u9fff]{2,6})"
    r"(?:和|与|及)(?P<b>[\u4e00-\u9fff]{2,6})[。.]?"
)


def _negative_pairs(claims):
    """仅以完整、肯定的“某物可同时调节甲和乙”为依据，定位把两项改成互斥的句子。"""
    for claim in claims.values():
        m = _ABILITY.fullmatch(claim)
        if not m or re.search("若|如|不|未|无|难|或|可能|或许|仅", claim):
            continue
        noun, verb, a, b = m.groups()
        for positive, negative in ((a, b), (b, a)):
            # 两个谓语必须同主语，避免把假想对照物的限制套到实物上。
            yield (
                re.compile(
                    rf"(?:^|[。！？；\n])(?:这(?:只|个|块|片|盏|种))?(?:{noun}|{noun[-2:]})"
                    rf"(?:只|仅)?(?:能|可|可以|能够){verb}{positive}[，,](?:但|却|而|但是)?"
                    rf"(?P<denial>(?:不能|无法|没法|不可){verb}{negative})(?=[。！；\n]|$)"
                ),
                claim,
            )


def review(lines, claims, *, title="", unit="镜"):
    """一格对应一段或一镜。空格子隔开对白，保留原镜号；引语屏蔽后下标不变。"""
    chunks = [s.strip() or "\n" for s in lines]
    if not chunks:
        return []
    starts = []
    offset = 0
    for chunk in chunks:
        starts.append(offset)
        offset += len(chunk)

    def hide_quote(m):
        # 引语收尾时仍保留断句边界，后镜以新句开头。
        if m[0][-2] in "。？！":
            return "□" * (len(m[0]) - 1) + "。"
        return "□" * len(m[0])

    text = QUOTED.sub(hide_quote, "".join(chunks))
    from .claim_limits import warnings
    from .binding import problems

    notes = warnings(text, claims)
    if unit != "镜":
        notes.extend(problems(text, claims))

    def flag(at, message):
        notes.append(f"第{bisect_right(starts, at)}{unit}{message}")

    for m in _INTRO.finditer(text):
        flag(m.start("tag"), f"去掉「{m['tag']}」的播报口吻，直接说出答案。")
    for m in re.finditer(
        r"(?:示意图|图解|画面|镜头)(?:里|上)?(?:只画|不画|只标|不添|要画|只拍|须|仅示|只呈现)|不添别的结构|再细的走法不猜",
        text,
    ):
        flag(
            m.start(),
            "删掉给制图人员的指令。用观众能看到的部位或已知去向描述边界，保留事实条件。",
        )
    for m in _PART.finditer(text):
        flag(m.start(), f"「{m[0]}」混淆了整件物体与局部。先拿起物件，再观察它的边缘。")
    known = title + "".join(claims.values())
    for m in _RECALL.finditer(text):
        prop = m["prop"]
        if prop not in known and prop not in text[: m.start()]:
            flag(
                m.start(),
                f"「{m[0]}」此前没在旁白中出现。先引入{prop}，或改写回扣，连同画面一起核对。",
            )
    for pattern, claim in _negative_pairs(claims):
        for m in pattern.finditer(text):
            flag(m.start("denial"), f"把并列能力说成了互斥，请核对原句「{claim}」。")
    for m in _PARALLEL.finditer(text):
        before = text[max(0, m.start() - 40) : m.start()].split("\n")[-1]
        after = text[m.end() : m.end() + 40].split("\n")[0]
        defined = re.search(
            r"(?:正交投影|正投影|投影是正交的)[^？；！]{0,23}$", before
        ) or re.match(
            r"[^。？；！]{0,18}(?:就是|称为|叫作?|是)(?:正交投影|正投影)", after
        )
        if (
            defined
            and not re.search(
                r"垂直|直角|法线|正对投影面|九十度角|斜投影|不一定|不等于|并不意味着|并非|还不够",
                before + after,
            )
            and not re.match(r"[^。；！]{0,18}[？?]", after)
        ):
            flag(
                m.start(),
                "讲正交投影时只说平行不够。说清投影线垂直于投影面，或省去不完整的定义。",
            )
    if any(
        "正交投影" in claim
        and "水平轴" in claim
        and re.search("横向(?:宽度|半径|直径)?不变", claim)
        for claim in claims.values()
    ):
        for m in _WIDTH.finditer(text):
            context = text[max(0, m.start() - 96) : m.start()]
            if not re.search(r"(?:正交投影|水平轴|水平直径)[^\n]*$", context):
                continue
            if re.search(
                r"回到|换成|换个|竖直轴|垂直轴|另一个|再看照片|透视|斜投影", context
            ):
                continue
            if re.search(
                r"是不是|是否|以为|误以为|错在|并非|难道|会不会|假如|如果|不是",
                context[-8:],
            ):
                continue
            if re.match(r"[^。；\n]{0,25}[？?]", text[m.end() :]):
                continue
            flag(
                m.start(),
                f"「{m[0]}」与固定水平轴的正交投影冲突。横向不变，检查纵向的描述。",
            )
    if _lamp(claims):
        for m in re.finditer("蜡烛|点起.{0,5}火|点燃|火苗上|勺底|瓷勺|烧纸", text):
            flag(
                m.start(),
                "避免明火演示和无关道具。换成阅读时调节照明的日常问题，以灯罩或右臂回到本件。",
            )
    return list(dict.fromkeys(notes))


def for_shots(shots, facts, title=""):
    lines = [
        "".join(
            row["text"] for row in shot.get("lines", ()) if row["speaker"] == "旁白"
        )
        if not shot.get("actor")
        and not shot.get("plate")
        and shot.get("visual") != "credit"
        and shot.get("kind") != "演绎"
        else ""
        for shot in shots
    ]
    from .binding import shot_notes
    return review(lines, facts, title=title) + [
        f"第{i}镜{note}" for i,shot in enumerate(shots,1)
        for note in shot_notes(shot,facts)
    ]
