"""按表演的物件、视线和情绪编排单人镜头。既有实物动作和片尾不得改动。"""

import re
from dataclasses import dataclass
from functools import lru_cache

from ..settings import save


@dataclass(frozen=True)
class Setup:
    scale: str
    move: str
    placement: str
    props: bool
    energy: int

    @property
    def text(self):
        return f"{self.scale}，{self.move}，{self.placement}"


SETUPS = (
    Setup("中景", "固定", "侧前方交代所处空间，留出完整双手与物件范围", True, 0),
    Setup("中近景", "小幅横移后停稳", "贴着手部动作走，面部与操作终点不出框", True, 2),
    Setup("近景", "缓慢推近", "眼神和口型清楚，背景逐渐虚化", False, 2),
    Setup("中近景", "固定", "微侧反打，前景保留双手和物件", True, 0),
    Setup("中景", "慢慢后撤", "先留住手和物件，再带出人物姿势和环境", True, 1),
    Setup("近景", "固定", "平视留出对方的方向，停在话音后的反应", False, 0),
    Setup("中近景", "轻微下摇停稳", "从视线落向手中物件，保留嘴部和操作终点", True, 1),
    Setup("半身中景", "小幅跟移", "贴着人物姿态变化，留出手部活动空间", True, 1),
    Setup("半身中景", "固定", "侧前方稍低机位，让手和人物视线同在画面里", True, 0),
    Setup("中近景", "极慢推近后停稳", "斜侧取景，手部和表情保留在同一景深内", True, 1),
)
HAND = re.compile(
    r"拿|接过|扯|提起|伸手|攥|握|捧|推开|按[在着住]|抬手|低头写|落笔|折|贴合|合拢|扣|捏|搁下|放下|收起|松开|递|裁|翻|拂|对准|拢|压|抹|指尖|双手|左手|右手|掌心"
)
DETAIL = re.compile(
    r"抬眼|抿|吞|眨|含泪|忍住|说不出口|不敢|低声|窘|怕|脸|眼神|动摇|屏息|害怕|盯|心疼|释然|哽"
)
OBJECT = re.compile(
    r"牍|纸|袖|笔|布|绳|信纸|手中|衣|册|匣|器物|铜器|虎符|边角|卷|木板|刀|把手|展签|托盘|印章|纸条"
)
MOVE = re.compile(r"起身|侧身|弯腰|移开|走|迈|退后|靠近|探身|俯身")
SCALE = re.compile(
    r"半身中景|胸像近景|微侧近景|单人近景|中近景|中远景|大特写|特写|近景|中景|全景|远景"
)
BAD = re.compile(
    r"只拍.{0,5}(?:脸|眼|面部)|只见.{0,4}(?:脸|眼|眉)|大头特写|不展示道具|面部大?特写|脸部大?特写|人脸特写|双手不入画"
)


def signals(item):
    fields = "，".join(
        str(item.get(k, "")) for k in ("say", "play", "frame", "action", "emotion")
    )
    hands = bool(HAND.search(fields) or item.get("key_action"))
    return {
        "hands": hands,
        "object": bool(OBJECT.search(fields)),
        "emotion": bool(DETAIL.search(fields)),
        "moving": bool(MOVE.search(fields)),
        "silent": item.get("who") in ("旁白", "空镜"),
    }


def choose(items):
    """最短路径。状态为上两个机位、连续同景别数与连续移动数。手物操作不能落入纯面部镜头。"""
    cues = [signals(x) for x in items]

    @lru_cache(maxsize=None)
    def best(i, prev=-1, older=-1, run=0, motion=0):
        if i == len(cues):
            return 0, ()
        v = cues[i]
        if v["silent"]:
            cost, rest = best(i + 1, -1, -1, 0, 0)
            return cost, (-1, *rest)
        options = []
        for k, s in enumerate(SETUPS):
            if v["hands"] and not s.props:
                continue
            if k in (1, 6) and not v["hands"]:
                continue
            if k == 7 and not v["moving"]:
                continue
            if k == 9 and not (v["hands"] and v["emotion"]):
                continue
            if not (v["hands"] or v["object"]) and k in (1, 3, 4, 6):
                continue
            same = prev >= 0 and SETUPS[prev].scale == s.scale
            level = run + 1 if same else 1
            track = motion + 1 if s.energy else 0
            cost = 0
            if i == 0 and k != 0:
                cost += 5
            if prev == k:
                cost += 13
            if older == k:
                cost += 2
            if same:
                cost += 2.2
            if level > 2:
                cost += 8
            if track > 1:
                cost += 3
            if track > 2:
                cost += 8
            if v["moving"] and k in (1, 4, 7):
                cost -= 3
            if v["emotion"] and not v["hands"] and k in (2, 5):
                cost -= 4
            if v["hands"] and k in (3, 6, 1):
                cost -= 1
            if k == 9:
                cost -= 1.3
            if k == 6 and v["object"]:
                cost -= 0.6
            if k == 8 and v["hands"]:
                cost -= 0.35
            if i + 1 == len(items) and k in (4, 5):
                cost -= 2
            if v["object"] and not s.props:
                cost += 1.5
            if not v["hands"] and not v["emotion"] and k == 2:
                cost += 2
            after, path = best(i + 1, k, prev, min(level, 3), min(track, 3))
            options.append((cost + after, (k, *path)))
        return min(options)

    path = best(0)[1]
    best.cache_clear()
    return path


def instructions(unit):
    return [
        SETUPS[k].text if k >= 0 else "无人物的环境或实物，遵循旁白对应关系"
        for k in choose(unit)
    ]


def arrange(shots, folder=None):
    """定稿时按实际动作再求一次。仅修改角色摄影参数，保留全部台词、左右、道具和动作。"""
    if any(s.get("plate") or s.get("key_action") or s.get("lock") for s in shots):
        return
    sections = []
    for i, s in enumerate(shots):
        if not s.get("actor") or s["visual"] != "h3":
            continue
        act = s.get("act")
        if not sections or sections[-1][0] != act or sections[-1][-1] + 1 != i:
            sections.append([act, i])
        else:
            sections[-1].append(i)
    report = []
    for act, *indices in sections:
        # frame 移除上次的机位前缀再评分，保证重跑不把机位文字误判为手部动作。
        items = [
            {
                "who": shots[i]["actor"],
                "say": shots[i]["lines"][0]["text"],
                "action": shots[i]["action"],
                "frame": shots[i]["frame"],
                "emotion": shots[i]["emotion"],
            }
            for i in indices
        ]
        for index, token, item in zip(indices, choose(items), items, strict=True):
            if token < 0:
                continue
            s = shots[index]
            setup = SETUPS[token]
            fields = signals(item)
            before = s.get("initial_camera", s["camera"])
            s["initial_camera"] = before
            s["camera"] = setup.text
            if not BAD.search(s["frame"]):
                original = s["frame"]
                changed = SCALE.sub(setup.scale, original, count=1)
                s["frame"] = (
                    changed if SCALE.search(original) else setup.scale + "，" + original
                )
            s["coverage"] = {
                "setup": token,
                "hands": fields["hands"],
                "framing": setup.scale,
                "move": setup.move,
            }
            report.append(
                {
                    "index": index + 1,
                    "act": act,
                    "original": before,
                    "camera": s["camera"],
                    "signals": fields,
                }
            )
    if folder is not None and report:
        save(
            folder / "camera-plan.json",
            {
                "shots": report,
                "initial": len({r["original"] for r in report}),
                "final": len({r["camera"] for r in report}),
            },
        )
