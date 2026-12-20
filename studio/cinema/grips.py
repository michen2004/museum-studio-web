"""衔接同场反打中角色自己的手和道具。仅检查明确写出的矛盾，不猜画外动作。"""

import re

_PROP = r"(?:布(?:匹|角|边|料|面)?|衣袖|袖口|钱币|铜钱|钱袋|木牍|书信|信纸|竹简|纸张|绳子|剪刀|笔杆|毛笔|手帕)"
_REST = re.compile(
    r"(?P<side>左|右)手(?:掌)?(?:仍|正|平|轻|轻轻)?(?:覆|搭|按|压|平放|摊|贴)(?:着|在|住)?(?P<prop>"
    + _PROP
    + r")"
)
_HELD = re.compile(
    r"(?P<grip>攥|抓紧|紧握|捏紧|握紧)(?:住|着|紧)?(?P<prop>"
    + _PROP
    + r")的(?P<side>[左右]?)手"
)
_CLOSE = re.compile(
    r"握住|抓住|握紧|收紧|攥紧|捏紧|攥住|攥起|拢住|抓紧|蜷起|扣紧|重新攥"
)
_CHANGE = re.compile(
    "片刻后|过了|之后|转场|次日|翌日|梦中|回忆|多年|另一边|后来|已经换"
)


def _name(prop):
    if prop.startswith("布"):
        return "布"
    return "钱币" if prop == "铜钱" else prop


def find(shots):
    last = {}
    notes = []
    for number, s in enumerate(shots, 1):
        actor = s.get("actor")
        if not actor or s.get("plate") or s.get("kind") != "演绎":
            continue
        prev = last.get(actor)
        last[actor] = (number, s)
        if not prev:
            continue
        j, old = prev
        if (
            number - j > 4
            or not s.get("motif")
            or old.get("motif") != s["motif"]
            or len(s.get("beats", [])) != 3
            or len(old.get("beats", [])) != 3
        ):
            continue
        end = old["beats"][-1]
        start = "。".join(s["beats"][:2])
        if _CHANGE.search(start) or _CLOSE.search(end):
            continue
        for grip in _HELD.finditer(start):
            name = _name(grip["prop"])
            if _CLOSE.search(start[: grip.start()]):
                continue
            matches = [
                p
                for p in _REST.finditer(end)
                if _name(p["prop"]) == name
                and (not grip["side"] or p["side"] == grip["side"])
            ]
            if len(matches) != 1:
                continue
            p = matches[0]
            if re.search("松开|拿开|移开|离开|抬起", end[p.end() :].split("。")[0]):
                continue
            notes.append(
                {
                    "index": number,
                    "previous": j,
                    "actor": actor,
                    "prop": name,
                    "cue": f"承接第{j}镜的“{p[0]}”，让{p['side']}手指尖慢慢收拢，再接本镜握住{name}的动作。",
                    "reason": f"{actor}在第{j}镜以“{p[0]}”结束，第{number}镜却直接写“{grip[0]}”。接住上次的手势，或先写清{p['side']}手如何收紧，再延续动作。",
                }
            )
            break
    return notes


def validate(history, seq):
    for mismatch in find(history + seq):
        if mismatch["index"] > len(history):
            raise ValueError(mismatch["reason"])
