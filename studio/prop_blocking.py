"""演员排练板中的桌面道具。只读取取景和动作描述，图标不代表馆藏原物。"""

import re
from dataclasses import dataclass

from . import art

# 在口播中出现的“布价”“寄钱”“读信”不能使相应道具凭空入画。
_CLOTH = "布匹"
_CASH = "钱币"
_NOTE = "木牍"
_SHEARS = "剪刀"
_INK = "砚台"
_BRUSH = "毛笔"
_NAMES = {
    _CLOTH: (
        r"一匹布|布匹|(?:粗|麻|夏)布(?!衣|衫|袖|袍|帽|鞋|裳|裙)|布卷|布角|布面|布边|布纹|布料|布条"
        r"|(?<![宣分发公散瀑遍密幕桌帆])布(?=[上与和、]|在[左右中]|$)|(?<=[按压攥拢覆抓捏拉推和与、])布(?!价|贵|贱|衣|袋|袍|幔)"
    ),
    _CASH: r"钱币|铜钱|几枚钱|一枚钱|(?<=[覆按拢捏握抚和与、])钱(?!袋|囊|价|庄)|钱(?=在[左右中]|币|与布|和布|旁|上方)",
    _NOTE: r"木牍|牍面|牍角|牍边",
    _SHEARS: r"剪刀|剪子",
    _BRUSH: r"毛笔|小笔|笔尖|笔杆",
    _INK: r"砚台",
}
_ALIASES = re.compile("|".join(f"(?P<{k}>{s})" for k, s in _NAMES.items()))
_ACTION = re.compile(
    "压|按|推|碰|拢|拂|抚|拨|攥|握|扶|点|手持|托住|置于|拿起|抬起|轻触|放|捏|拉|抓|拍|触|悬|移向|转向|覆|伸向|停在|松开|收回"
)
_DESK = re.compile("桌面|桌上|桌边|桌前|桌沿|案面|案上|案边|案角|案几|案前|案沿|案中|木案|横陈|织机")
_QUOTE = re.compile('“[^”]*”|「[^」]*」|「[^」]*$|"[^"]*"')
_SKIP = re.compile(
    "不画|不要|不加|不可见|不露|不入[镜画]|不展示|不出现|不摆|不放|不显示|不见|不得|未呈现|未摆|禁止|没有|(?:^|上|里|并)无|未见|看不到|尚未|未入画|已移出|移出画|假想|想象|提到|谈到|说到|念到"
)
_HIDDEN = re.compile("画外|镜外|框外|画面外|画框外")
_LOOK = re.compile("目光|眼神|视线|看向|望向|瞥向|低头看|垂眼|盯")
_YELLOW = "#F7D394"
_GREEN = "#75D6C4"
_DARK = "#13292B"


@dataclass(frozen=True)
class Hand:
    side: str
    item: str
    text: str


@dataclass(frozen=True)
class Blocking:
    points: dict
    hands: tuple
    moves: dict
    grouped: bool
    scene: bool
    desk: bool


def _phrases(text):
    return [s.strip() for s in re.split("[，。；,;]", _QUOTE.sub("", text)) if s.strip()]


def _objects(text):
    return [m.lastgroup for m in _ALIASES.finditer(text)]


def _touches(text, visible):
    """按明确的手势分组。后续短句省略主语时沿用前一只手。"""
    side = ""
    best = {}
    text = re.sub("(?<=[钱币布角面边牍卷刀子])(?:、|并|及|同时)?(?=[左右]手)", "，", text)
    for phrase in _phrases(text):
        m = re.search("[左右]手", phrase)
        if m:
            side = m[0]
        if _SKIP.search(phrase) or _HIDDEN.search(phrase) or _LOOK.search(phrase):
            continue
        if not (_ACTION.search(phrase) and (side or re.search("手|掌|指|搁|覆|拢", phrase))):
            continue
        hits = [item for item in _objects(phrase) if item in visible]
        if not hits:
            continue
        target = hits[0] if re.search("往|朝|向.+侧|推至", phrase) else hits[-1]
        strength = (
            4
            if re.search("拢|拨|抚平|轻推|覆住|放在|移向|握住|轻拉|微抬", phrase)
            else 1
            if re.search("松开|从|收回|抬起|停在", phrase)
            else 3
        )
        if side not in best or strength >= best[side][0]:
            best[side] = (strength, Hand(side, target, phrase))
    # “覆钱的手松开，右手转而按布”描述先后关系，并不能据此再添一只手。
    if "" in best and len(best) > 1 and (len(best) >= 3 or best[""][0] == 1 or "转而" in text):
        del best[""]
    return tuple(hand for _, hand in list(best.values())[:2])


def _objects_in_view(frame, action):
    shown = set()
    denied = set()
    for original, words in ((True, frame), (False, action)):
        for phrase in _phrases(words):
            hits = _objects(phrase)
            if not hits:
                continue
            if _SKIP.search(phrase):
                if original:
                    denied.update(hits)
                continue
            if _HIDDEN.search(phrase):
                # “望向画外某人握住剪刀的手”不否定本镜人物手中另有一把剪刀。
                if original and not _LOOK.search(phrase):
                    denied.update(hits)
                continue
            if _LOOK.search(phrase) or re.search("台词|提及|画中画|回想|担心", phrase):
                continue
            if original or _DESK.search(phrase) or _ACTION.search(phrase):
                shown.update(hits)
    return shown - denied


def _track_visibility(shown, beats, now):
    """明确入画或出画才改变道具可见性，不用后续动作倒推起幅里有道具。"""
    seen = set()
    for beat in beats:
        for phrase in _phrases(beat["text"]):
            entry = re.search("入画|移入镜头|拿进画面", phrase)
            exit_ = re.search("移出画|拿出画|离开画面|收进袖|退到画外", phrase)
            if not (entry or exit_) or _LOOK.search(phrase) or (not exit_ and _SKIP.search(phrase)):
                continue
            for key in _objects(phrase):
                if beat["start"] <= now:
                    if exit_:
                        shown.discard(key)
                    else:
                        shown.add(key)
                elif key not in seen and entry:
                    shown.discard(key)
                seen.add(key)


def _order(frame, shown):
    """用屏幕坐标放物；人物反打时不可擅自镜像已写明的布、币位置。"""
    order = [k for k in (_CLOTH, _NOTE, _CASH, _SHEARS, _BRUSH, _INK) if k in shown]
    anchors = {}
    for part in _phrases(re.sub("、(?=.{0,6}在[左右中]|[左右]侧)", "，", frame)):
        items = set(_objects(part)) & shown
        if not items:
            continue
        for side, value in (("左", -1), ("右", 1)):
            if re.search(
                rf"(?:^|在|偏|位于|画面|案面|案上|桌面|桌上){side}(?:侧|缘|边|方|端|下|上|$)", part
            ) and not re.search(f"{side}侧窗|{side}侧光", part):
                anchors.update({k: value for k in items})
        if re.search("在中间|在画面中$|在案中|居中|中央", part) and len(items) == 1:
            anchors[next(iter(items))] = 0
        if "之间" in part and _NOTE in items and _CASH in items and _CLOTH in items:
            anchors[_NOTE] = 0
    # 明确最左、最右优先。另两件分列布匹或木牍两侧。
    order.sort(key=lambda k: anchors.get(k, 0))
    if len(order) == 3:
        for k in order:
            if anchors.get(k) == 0:
                order.remove(k)
                order.insert(1, k)
                break
    if not anchors:
        # 人台为正侧面排练视角，未指定物件位置时，让双手按自然方向落到各自目标。
        targets = {hand.side: hand.item for hand in _touches(frame, shown)}
        if "右手" in targets and "左手" in targets and targets["右手"] != targets["左手"]:
            sides = {targets["右手"]: -1, targets["左手"]: 1}
            order.sort(key=lambda k: sides.get(k, 0))
    return order, anchors


def arrange(row, pose=None):
    """返回绘图所需相对位置，拒绝猜测画外目标、缺失参考照或没有取景依据的道具。"""
    scene = row.get("role") == "情境"
    if (
        not scene
        and (row.get("role") != "人物" or not pose or len(row.get("people", [])) > 1)
        or row.get("plate")
        or row.get("images")
        or row.get("diagram")
        or row.get("match")
        or any(v.get("severity") == "blocking" for v in row.get("issues", []))
    ):
        return None
    frame, action = row.get("frame", ""), row.get("action", "")
    if re.search("实物照片|馆藏原图|拓片|虎符|枪|刀剑|武器", frame + action):
        return None
    desk = bool(_DESK.search(frame + action))
    shown = _objects_in_view(frame, action)
    if pose and row.get("beats"):
        _track_visibility(shown, row["beats"], pose["frame"])
    if pose and pose.get("offscreen"):
        explicit = {
            item
            for phrase in _phrases(frame)
            if not _HIDDEN.search(phrase) and not _LOOK.search(phrase)
            for item in _objects(phrase)
        }
        shown.difference_update(set(_objects(pose.get("prop", ""))) - explicit)
    if not shown or not shown & {_CLOTH, _CASH, _SHEARS, _NOTE}:
        return None
    if scene and not desk:
        return None
    if not scene and not (desk or shown & {_CLOTH, _CASH, _SHEARS}):
        return None
    # 单人持笔特写继续由原悬笔与落笔图层绘制。
    if not scene and shown <= {_BRUSH, _NOTE, _INK} and _BRUSH in shown:
        return None
    stage = pose.get("text", "") if pose else ""
    first = pose and pose.get("frame") == row.get("start")
    last = pose and row.get("beats") and pose.get("frame") == row["beats"][-1]["start"]
    hand_source = frame + "；" + stage if first else stage
    hands = () if scene or pose.get("hand_out") else _touches(hand_source, shown)
    other = [k for k in (_BRUSH, _INK) if k in shown]
    main, anchors = _order(frame, shown - set(other))
    sign = -1 if row.get("side") else 1
    n = len(main)
    center = 800 + (0 if scene else sign * 125)
    stretch = 485 if scene else 430
    points = {}
    if n == 4:
        center, stretch = 800, 567
    for i, item in enumerate(main):
        t = 0 if n == 1 else i * 2 / (n - 1) - 1
        x = center + round(t * stretch * (0.66 if n == 2 and not scene else 1))
        if n == 1 and item in anchors:
            x = 800 + anchors[item] * 400
        y = 450 if scene else 690
        if not scene and item == _NOTE and re.search("木牍[^，；。]{0,7}靠后", frame):
            y -= 72
        points[item] = (x, y)
    for i, item in enumerate(other):
        points[item] = (center - 135 + 230 * i, 523) if not scene else (1185 + 230 * i, 275)
    # 起幅到落幅只移动原动作明示的目标。位移是构图提示，不折算实际距离。
    moves = {}
    action_to_date = action
    if pose and row.get("beats"):
        action_to_date = "；".join(b["text"] for b in row["beats"] if b["start"] <= pose["frame"])
    action_to_date = re.sub("[，,](?=往自己|轻拉|拨回)", "", action_to_date)
    motion = "；".join(s for s in _phrases(action_to_date) if not _SKIP.search(s) and not _HIDDEN.search(s))
    for k, (x, y) in points.items():
        dx = dy = 0
        if (
            k == _CASH
            and _CLOTH in shown
            and re.search("钱币[^，。；]{0,17}(?:往|朝|向)布[^，。；]{0,8}拢", motion)
        ):
            dx = (80 if n == 4 else 120) * (1 if points[_CLOTH][0] > x else -1)
        if k == _CLOTH and re.search(
            "(?:布匹|布卷|布角)(?!一侧)[^。；]{0,20}(?:往自己|收拢|拨回|轻拉)", motion
        ):
            dx = -sign * 62
        if k == _SHEARS and re.search("握剪刀|剪刀.{0,4}半空", frame) and first:
            dy = -133
        if k == _NOTE and re.search("木牍[^，。；]{0,8}微抬", stage):
            dy = -107
        if k == _NOTE and re.search("木牍[^，。；]{0,8}推至", stage):
            dy = -55
        if (dx or dy) and not scene and (not first or dy):
            points[k] = (x + dx, y + dy)
            if not last and not first:
                moves[k] = (x, y)
    grouped = bool(not first and _CASH in shown and re.search("钱币[^。；]{0,21}拢", motion))
    return Blocking(points, hands, moves, grouped, scene, desk)


def _prop(d, name, x, y, scale, grouped, single):
    """道具只用颜色与轮廓区分，木牍、币面均留白。"""

    def point(u, v):
        return (round(x + u * scale), round(y + v * scale))

    def polygon(vertices, color):
        d.polygon([point(*v) for v in vertices], fill=color)

    def line(vertices, color, width=3):
        art.line(d, [point(*v) for v in vertices], color, max(1, round(scale * width)))

    def oval(u, v, w, h, fill, edge=None, weight=2):
        d.ellipse(
            (*point(u - w, v - h), *point(u + w, v + h)), fill=fill, outline=edge, width=round(weight * scale)
        )

    if name == _CLOTH:
        # 折叠的布层、卷边、细线只示材质。
        for dy, c in [(38, "#966855"), (17, "#BE8059"), (0, "#D69667")]:
            polygon([(-153, dy + 39), (-105, dy - 78), (143, dy - 73), (111, dy + 46)], c)
            line([(-151, dy + 38), (105, dy + 46), (141, dy - 71)], "#F4CAA0", 6)
        for i in range(8):
            x1 = -74 + 25 * i
            line([(x1, -69), (x1 - 37, 34)], "#B77A51", 2)
        for i in range(6):
            v = -66 + 18 * i
            line([(-88 - i * 6, v), (115 - i * 5, v + 5)], "#E5AB76", 2)
        polygon([(-105, -76), (-62, -75), (-100, 49), (-150, 39)], "#EEB88E")
        for k in range(14):
            u = -147 + 18 * k
            line([(u, 76), (u - 4, 92)], "#E6BC8F", 4)
    elif name == _NOTE:
        polygon([(-165, 63), (142, 63), (162, -56), (161, -38), (145, 78), (-165, 78)], "#8F623D")
        polygon([(-165, 63), (-138, -65), (161, -56), (142, 66)], "#D6B17C")
        line([(-165, 63), (-138, -65), (161, -56), (142, 66), (-165, 63)], "#F6DEAB", 5)
        # 仅画边沿和木色块，不用伪文字替代真实释文。
        line([(-145, 29), (-124, -49), (80, -44)], "#E7C799", 3)
    elif name == _CASH:
        positions = (
            [(0, 0)]
            if single
            else ([(-44, -22), (54, -10), (-9, 45)] if grouped else [(-62, -29), (74, -13), (-7, 55)])
        )
        for u, v in positions:
            oval(u, v + 10, 53, 36, "#72532F")
            oval(u, v, 53, 36, "#CA9040", "#FFE19A", 5)
            oval(u, v, 38, 24, None, "#F9C973", 3)
    elif name == _SHEARS:
        for sign in [-1, 1]:
            oval(-93, sign * 40, 52, 35, None, "#B6CBC3", 14)
            line([(-63, sign * 37), (-8, 0), (137, -sign * 39)], "#DAE8DD", 13)
        oval(-7, 0, 18, 18, _YELLOW, _DARK, 4)
    elif name == _BRUSH:
        line([(-120, 23), (89, -18)], "#DFBB7F", 14)
        polygon([(87, -24), (87, -10), (137, -26)], "#F6EFE0")
    elif name == _INK:
        oval(0, 0, 83, 34, "#1E3337", "#889B92", 8)
        oval(0, -3, 55, 17, "#0A1F24")


def _arm(d, root, tip, direction, hand, skin, sleeve):
    """在物件上缘停手，留出足够空间辨认手下的目标。"""
    tx, ty = tip
    sx = root[0]
    wx, wy = tx - direction * 129, ty - 56
    elbow = (round((sx + wx) * 0.5) - direction * 51, max(455, min(wy - 40, 535)))
    for width, color in ((113, "#15282A"), (96, sleeve)):
        art.line(d, [root, elbow, (wx, wy)], color, width)
        art.dot(d, *elbow, width // 2, color)
    art.line(d, [(wx - direction * 11, wy - 39), (wx - direction * 48, wy + 33)], "#9EA796", 8)

    def pt(x, y):
        return wx + direction * x, wy + y

    def path(pts, w):
        art.line(d, [pt(*v) for v in pts], skin, w)

    path([(-2, -4), (24, -2), (50, 13), (74, 14)], 54)
    path([(13, -9), (49, -26), (79, -13)], 19)
    extended = (
        2
        if re.search("两指|食指[与和、]中指", hand.text)
        else 1
        if re.search("食指|指尖|指向|点", hand.text)
        else 4
    )
    for k in range(4):
        length = 127 - k * 5 if k < extended else 88 - 4 * k
        path([(56, 5 + 12 * k), (length - 20, 18 + 10 * k), (length, 44 + 8 * k)], 11)


def draw(d, row, pose, board, eye=None):
    """绘在 1600 × 900 人物构图层。青色沿用视线标识，金色只用于操作示意。"""
    if board.scene:
        d.rectangle((55, 141, 1545, 797), fill="#284340")
        d.polygon([(165, 143), (607, 143), (1056, 796), (564, 796)], fill="#34514B")
    elif board.desk:
        rear = 472 if _BRUSH in board.points or _INK in board.points else 559
        d.polygon([(101, rear), (1499, rear), (1596, 892), (4, 892)], fill="#294442")
        art.line(d, [(101, rear), (1499, rear)], "#67847C", 4)
    else:
        d.rounded_rectangle((65, 572, 1535, 885), 32, fill="#254340", outline="#53716B", width=3)
    for k, (x, y) in board.points.items():
        small = k in (_BRUSH, _INK)
        scale = 0.81 if small else (1.37 if len(board.points) < 4 else 1.06) if board.scene else 1
        _prop(
            d, k, x, y, scale, board.grouped, bool(re.search("一枚钱|单枚钱", row["frame"] + row["action"]))
        )
        label_y = (201 if board.scene else 446) if small else (697 if board.scene else 839)
        art.tx(d, x, label_y, k, 60 if not small else 31, "#F8E9CD", "b", "mm")
    if board.scene:
        art.tx(d, 800, 225, "案上道具   /   位置示意", 42, _GREEN, "b", "mm")
        art.tx(d, 800, 852, "非馆藏图版   ·   不复原实物形制、文字与尺寸", 31, "#F6E8CF", "b", "mm")
        return
    side = row["side"]
    actor_x = 1145 if side else 455
    sign = -1 if side else 1
    if eye and pose["gaze"]:
        gaze = _objects(pose["gaze"])
        target = next((p for p in reversed(gaze) if p in board.points), None)
        tx, ty = eye
        if target and not re.search("抬眼|望向.*画外|移向.*画外|抬向", pose["gaze"]):
            x, y = board.points[target]
            dest = x, y - 129
        else:
            dest = tx + sign * 420, ty
        art.arrow(d, tx, ty, *dest, _GREEN)
        art.dot(d, *dest, 8, _GREEN)
    look = row.get("performance", {}).get("look", "")
    sleeve = "#4C687C" if "靛蓝" in look else "#886041" if "褐" in look else "#60837E"
    for n, hand in enumerate(board.hands):
        x, y = board.points[hand.item]
        other = next((h for h in board.hands if h != hand and h.item == hand.item), None)
        if other:
            x += -94 if hand.side == "右手" or not hand.side and n == 0 else 94
        elif hand.item == _CLOTH and re.search("边|角", hand.text):
            x += 100 if actor_x > x else -100
        elif hand.item == _CASH and "旁" in hand.text:
            x += 86 if actor_x > x else -86
        elif hand.item == _SHEARS:
            x += 22 if "刀背" in hand.text or "刃口" in hand.text else -76
        shoulder = -128 if hand.side == "右手" else 128 if hand.side == "左手" else sign * 118
        root = (actor_x + shoulder, 539)
        above = bool(re.search("悬|上方|虚点", hand.text))
        _arm(d, root, (x, y - (123 if above else 44)), 1 if x > root[0] else -1, hand, _YELLOW, sleeve)
    for item, (x, y) in board.moves.items():
        u, v = board.points[item]
        if x != u:
            direction = 1 if u > x else -1
            tip = u + 55 * direction
            art.line(d, [(x - 48 * direction, y + 101), (tip - 20 * direction, v + 101)], _YELLOW, 8)
            d.polygon(
                [(tip, v + 101), (tip - 27 * direction, v + 87), (tip - 27 * direction, v + 115)],
                fill=_YELLOW,
            )
        elif v != y:
            art.arrow(d, x + 174, y, u + 174, v, _YELLOW)
