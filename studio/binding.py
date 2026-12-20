"""只对本镜有明确左右侧的持物断言设下限。通过本检查仍须交语义复核。"""

import re
from typing import NamedTuple


class Grip(NamedTuple):
    side: str
    action: str
    obj: str


_SIDE = r"(?P<side>[左右])(?:边的|侧的|边|侧)?(?:手臂|手掌|手|小臂|臂)"
_ACTION = r"(?P<verb>握持|捧持|托举|举起|托起|拿起|托|端|捧|抱|提|握|举|持|执|拿|攥|擎|拎)(?:着|住|在|起|稳)?"
_OBJ = r"(?P<obj>灯罩|灯盘|灯座|灯盏|宫灯|铜灯|灯|铜剑|长剑|剑|盾牌|盾|戈|矛|刀|弓|箭|杖|杯|碗|壶|鼓槌|鼓|花瓶|瓶|盘|书卷|简牍|竹简|钱袋|布匹|剪刀|铜钱|虎符|符节)"
_ADJ = r"(?:这|那)?(?:一|两)?(?:只|盏|把|支|面|块|柄|枚|个|件|根|杆)?"
_LINK = r"(?:中|上|里|掌心|本来|原本|还|也|正|是|正是|所|负责|紧紧|轻轻|用来|除了|除|不仅|既|已经|一直|伸出|用以|在|向上|往上|用于|就|的|要|高高|高|紧|轻|稳稳){0,5}"
_PATTERNS = (
    re.compile(_SIDE + _LINK + _ACTION + _ADJ + _OBJ),
    re.compile(
        _ACTION
        + _ADJ
        + _OBJ
        + r"(?:的|的是|的是她的|的这条|的那只|的这只|的那条|的是宫女的)"
        + _SIDE
    ),
    re.compile(
        _OBJ
        + r"(?:是|则|正|一直)?(?:被|由)(?:她|他|宫女|人像)?(?:的)?(?:用)?"
        + _SIDE
        + _LINK
        + _ACTION
    ),
)
_IGNORE = re.compile(
    r"(?:不能证明|未交代|不能推断|无法判断|不确定|不清楚|并非|不是|并不是|不画|禁止|不应|不可|不要|能否|是否|是不是|假设|假如|如果|未说明)(?:是|用|宫女|这条|她|他|的){0,4}$"
)
_GENERAL = {"持", "执", "握持", "拿"}
_OBJS = {
    "灯盏": "灯",
    "宫灯": "灯",
    "铜灯": "灯",
    "长剑": "剑",
    "铜剑": "剑",
    "盾牌": "盾",
}
_VERBS = {"捧持": "捧", "攥": "握", "举起": "举", "拎": "提"}


def _grips(text, *, evidence=False):
    for clause in re.split(r"[。！？?!；;\n]", re.sub(r"[ \t]", "", text)):
        for pattern in _PATTERNS:
            for m in pattern.finditer(clause):
                tail = clause[m.end() :]
                if _IGNORE.search(clause[: m.start()]) or re.match(
                    r"^(?:吗|么|还是|与否|是否)", tail
                ):
                    continue
                if evidence and re.search(
                    "可能|或许|疑似|未证实|[据推]测|尚无|未见|没有|不确定|假如|假设",
                    clause,
                ):
                    continue
                obj, verb = m["obj"], m["verb"]
                yield Grip(m["side"], _VERBS.get(verb, verb), _OBJS.get(obj, obj)), m[0]


def problems(text, claims):
    if not re.search("[左右]", text):
        return []
    allowed = [g for claim in claims.values() for g, _ in _grips(claim, evidence=True)]
    notes = []
    for grip, quote in _grips(text):
        if any(
            g.side == grip.side
            and g.obj == grip.obj
            and (g.action == grip.action or grip.action in _GENERAL)
            for g in allowed
        ):
            continue
        notes.append(
            f"“{quote}”缺少同一条核准依据同时说明左右侧、动作和所持物。删去无据的动作归属，保留已证实的部位用途。"
        )
    return list(dict.fromkeys(notes))


def shot_notes(s, facts):
    if s.get("visual") == "credit" or s.get("kind") == "演绎" or s.get("actor"):
        return []
    claims = {k: facts[k] for k in s.get("evidence", ()) if k in facts}
    checks = {
        "口播": "".join(
            l["text"] for l in s.get("lines", []) if l.get("speaker") in (None, "旁白")
        ),
        "画面": "\n".join(
            str(s.get(k) or "") for k in ("frame", "action", "label", "caption")
        ),
    }
    return [
        f"{part}中{note}"
        for part, text in checks.items()
        for note in problems(text, claims)
    ]


def find(shots, pack):
    facts = {f["id"]: f["claim"] for f in pack.get("approved", [])}
    return [
        {"index": i, "reason": reason, "line": ""}
        for i, s in enumerate(shots, 1)
        for reason in shot_notes(s, facts)
    ]
