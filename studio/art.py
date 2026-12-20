"""逐帧绘制矢量示意、照片观察和字幕安全框。所有桥梁尺寸均为画布坐标。"""

from math import sin, cos, pi, sqrt, radians
from functools import lru_cache
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
from .settings import ROOT

W, H = 1280, 720
GOLD = "#ffbd71"
BLUE = "#74e5db"
PALE = "#f2eedf"
MUTE = "#9db7bd"
BG = "#0b202d"
INK = "#31271e"
RUST = "#a4462c"


def clamp(x):
    return max(0, min(1, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


@lru_cache(128)
def font(size, face=""):
    files = {"b": "msyhbd.ttc", "s": "simsun.ttc", "m": "consola.ttf", "": "msyh.ttc"}
    path = Path(os.getenv("MUSEUM_FONTS", "C:/Windows/Fonts")) / files[face]
    return ImageFont.truetype(str(path), size)


def tx(d, x, y, text, size, color=PALE, face="", anchor="lm"):
    d.text((x, y), str(text), font=font(size, face), fill=color, anchor=anchor)


def wrap(d, x, y, text, size, limit, color, face="", gap=1.55):
    line = ""
    rows = []
    for c in text:
        if font(size, face).getlength(line + c) > limit and c not in "，。！？、）》":
            rows.append(line)
            line = ""
        line += c
    if line:
        rows.append(line)
    for i, z in enumerate(rows):
        tx(d, x, y + i * size * gap, z, size, color, face)
    return len(rows)


def line(d, points, c, w=2):
    d.line(points, fill=c, width=w, joint="curve")


def dot(d, x, y, r, c):
    d.ellipse((x - r, y - r, x + r, y + r), fill=c)


def arrow(d, x, y, u, v, c):
    line(d, [(x, y), (u, v)], c, 3)
    a, b = u - x, v - y
    k = max(1, sqrt(a * a + b * b))
    a /= k
    b /= k
    d.polygon(
        [(u, v), (u - 13 * a - 6 * b, v - 13 * b + 6 * a), (u - 13 * a + 6 * b, v - 13 * b - 6 * a)], fill=c
    )


def tag(d, x, y, text, c=BLUE):
    w = font(19, "b").getlength(text) + 30
    d.rounded_rectangle((x - w / 2, y - 20, x + w / 2, y + 20), 7, BG, outline=c, width=1)
    tx(d, x, y, text, 19, c, "b", "mm")


def grid_back():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for k in range(0, W, 32):
        line(d, [(k, 0), (k, H)], "#102c3b", 1)
    for k in range(0, H, 32):
        line(d, [(0, k), (W, k)], "#102c3b", 1)
    return im


GRID = grid_back()


def head(im, plan, s, p, light=False):
    d = ImageDraw.Draw(im)
    accent = RUST if light else GOLD
    main = INK if light else PALE
    muted = "#796b58" if light else MUTE
    tx(d, 60, 43, "物  证    /    " + plan["direction"]["style"], 20, accent, "b")
    tx(
        d,
        1220,
        43,
        plan["title"][:20] + f"     {s['index']:02}   /   {len(plan['shots']):02}",
        19,
        muted,
        "",
        "rm",
    )
    line(d, [(60, 76), (1220, 76)], "#c4b9a0" if light else "#324d55", 1)
    line(d, [(60, 76), (60 + 1160 * (s["index"] - 1 + p) / len(plan["shots"]), 76)], accent, 3)
    tx(d, 60, 123, s["label"], 38, main, "b")
    tx(d, 1220, 123, s["kind"] + "   /   " + ("  ".join(s["evidence"]) or "创作"), 20, muted, "", "rm")
    return d


def curve(x, outer=False):
    return 1055 - sqrt((765 if outer else 737) ** 2 - (x - 640) ** 2)


def deck(x):
    return 237 + 41 * ((x - 640) / 545) ** 2


def arc(x, r, b, h):
    return [(x + j, b - h * sqrt(max(0, 1 - (j / r) ** 2))) for j in range(-r, r + 1)]


HOLES = [(208, 56, 375, 65), (329, 39, 328, 40), (951, 39, 328, 40), (1072, 56, 375, 65)]


def hole(h):
    x, r, b, k = h
    return arc(*h) + [(u, curve(u, True) - 1) for u in range(x + r, x - r - 1, -2)]


@lru_cache(2)
def stone():
    im = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(im)
    span = list(range(95, 1186))
    d.polygon(
        [(x, deck(x)) for x in span] + [(x, min(506, curve(x, True) + 2)) for x in reversed(span)],
        fill="#3f5862",
    )
    for x in range(103, 1185, 28):
        line(d, [(x, deck(x) + 1), (x, min(506, curve(x, True)))], "#4a626a", 1)
    for x in [95, 1080]:
        d.rectangle((x, 431, x + 105, 511), fill="#46606b", outline="#adc8c7", width=2)
        for k in range(451, 510, 20):
            line(d, [(x, k), (x + 105, k)], "#a0b9b9", 1)
    ab = range(165, 1116)
    d.polygon([(u, curve(u, True)) for u in ab] + [(u, curve(u)) for u in reversed(ab)], fill="#bed0c9")
    for j in range(166, 1116, 21):
        line(d, [(j, curve(j, True)), (j + (640 - j) * 0.037, curve(j))], "#45646a", 2)
    line(d, [(u, curve(u)) for u in ab], PALE, 3)
    for x, r, b, k in HOLES:
        d.polygon(hole((x, r, b, k)), fill=(0, 0, 0, 0))
        line(d, arc(x, r, b, k), "#c5d8d2", 6)
        for u in (x - r, x + r):
            line(d, [(u, b), (u, curve(u, True))], "#c5d8d2", 4)
    line(d, [(u, deck(u)) for u in span], "#abc5c2", 9)
    line(d, [(u, deck(u) - 20) for u in span], "#97b3b1", 3)
    for u in range(98, 1185, 27):
        line(d, [(u, deck(u) - 20), (u, deck(u))], "#a5beba", 3)
    return im


def bridge_view(plan, s, p, t):
    im = GRID.copy()
    d = head(im, plan, s, p)
    m = s["motif"]
    if m in ("ribs", "parallel"):
        n = round(28 * ease(p * 1.35)) if m == "ribs" else 28
        tx(d, 104, 225, "从上方看主拱", 26, MUTE)
        tx(d, 102, 320, f"{n:02}", 96, GOLD, "m")
        tx(d, 228, 334, "/  28 道", 23, PALE)
        for j in range(28):
            x = 424
            y = 184 + j * 12
            c = BLUE if j < n else "#385866"
            d.rounded_rectangle((x, y, 1124, y + 8), 3, fill=c)
            if j == int(28 * p) and m == "parallel":
                d.rectangle((x, y, 1124, y + 8), GOLD)
        arrow(d, 424, 545, 1124, 545, PALE)
        arrow(d, 382, 188, 382, 515, MUTE)
        tx(d, 105, 426, "横向数拱券", 23, BLUE)
        tx(d, 105, 464, "纵向看跨度", 23, BLUE)
        tx(d, 774, 575, "沿桥长方向", 20, PALE, "", "mm")
    else:
        water = {
            "low": 492 - 21 * ease(p),
            "rise": 471 - 144 * ease(p),
            "flow": 327 - 8 * ease(p),
            "compare": 319,
        }
        y = water.get(m, 481)
        for j in range(5):
            edge = [(x, y + 8 * j + 3 * sin(x / 37 + t * 2 + j * 0.55)) for x in range(92, 1191, 3)]
            d.polygon(
                edge + [(1190, 536), (92, 536)],
                fill=["#50b7c5", "#2e8198", "#23687b", "#1d526a", "#1b485a"][j],
            )
        for j in range(75):
            u = (j * 131 + t * (31 + j % 21)) % 1070 + 98
            v = y + 8 + (j * 73 % 997) / 997 * (522 - y)
            line(d, [(u, v), (u + 7 + j % 21, v)], "#4c9dac", 1)
        im.paste(stone(), mask=stone().getchannel("A"))
        filled = {"fill": ease(p * 1.5), "mass": 1, "remove": 1 - ease(p * 1.25), "compare": 1}.get(m, 0)
        for j, h in enumerate(HOLES):
            x, r, b, k = h
            if filled > 0 and (m != "compare" or x < 640):
                shape = hole(h)
                cutoff = int(
                    curve(x - r if x < 640 else x + r, True)
                    + (b - k - curve(x - r if x < 640 else x + r, True)) * filled
                )
                d.polygon([(u, max(v, min(cutoff, curve(u, True)))) for u, v in shape], fill="#be794f")
            if m in (
                "hero",
                "count",
                "shoulder",
                "rhythm",
                "return",
                "mass",
                "remove",
                "fill",
                "flow",
                "compare",
                "load",
            ):
                col = GOLD if m != "count" or j <= int(p * 5) else "#d3dbce"
                line(d, arc(*h), col, 6)
                if m == "count" and j <= int(p * 5):
                    dot(d, x, b - 6, 18, GOLD)
                    tx(d, x, b - 6, j + 1, 22, BG, "b", "mm")
            if m in ("mass", "load") and (m == "load" or p * 5 > j):
                arrow(d, x, 164 + 5 * sin(4 * t), x, 225, GOLD)
        if m in ("hero", "history", "span", "rhythm", "protect", "return"):
            pts = [(x, curve(x) + 2) for x in range(174, 175 + int(929 * ease(p * 1.5)))]
            if len(pts) > 1:
                line(d, pts, GOLD, 5)
            dot(d, *pts[-1], 6, GOLD)
        if m == "history":
            tx(d, 640, 412, "隋代　 ·　 李春　 ·　 安济桥", 30, PALE, "s", "mm")
        if m in ("protect", "limits"):
            tx(
                d,
                640,
                412,
                "1961   /   第一批全国重点文物保护单位" if m == "protect" else "定性示意    ≠    定量计算",
                26,
                PALE,
                "b",
                "mm",
            )
        if m == "span":
            arrow(d, 220, 452, 1060, 452, GOLD)
            tag(d, 640, 431, "一座主拱")
        if m in ("shoulder", "rhythm", "return"):
            for x in (252, 1028):
                tag(d, x, 188, "桥肩" if m == "shoulder" else "两座小拱", GOLD)
        if m == "compare":
            tag(d, 320, 187, "左侧假设填实", GOLD)
            tag(d, 960, 187, "右侧保留小拱")
            line(d, [(640, 160), (640, 540)], "#94aea6", 2)
        if m in water:
            tag(
                d,
                640,
                183,
                {"low": "较低水位", "rise": "水位上升", "flow": "更多空间可过水", "compare": "同一水位"}[m],
            )
        lbl = dict(
            hero="主拱  ×  1       小拱  ×  4",
            fill="假设　/　把孔洞填实",
            load="自重　/　结构自身的重量",
            remove="敞肩　/　减少自重",
            mass="相同材料　/　填入越多，质量越大",
            **{"return": "减轻自重      ＋      增加过水空间"},
            shoulder="桥面和拱背之间",
            flow="蓝色表示水位覆盖的区域",
        )
        tx(d, 640, 574, lbl.get(m, "赵州桥    /    侧立面示意"), 23, PALE, "", "mm")
    tx(d, 60, 612, "构造示意   ·   非测绘比例", 16, MUTE)
    tx(d, 1220, 612, "安济桥     /     河北赵县", 16, MUTE, "", "rm")
    return im


@lru_cache(4)
def picture(path, w, h):
    with Image.open(path) as pic:
        return ImageOps.contain(pic.convert("RGB"), (w, h), Image.Resampling.LANCZOS)


def jar_view(plan, s, p, t):
    im = Image.new("RGB", (W, H), "#f2ebdc")
    d = head(im, plan, s, p, True)
    m = s["motif"]
    if m == "detail":
        # 原照内的一处圈纹。首拍不抢答全图有几处。
        with Image.open(ROOT / "media/jar/photo.jpg") as src:
            if src.size != (262,230):
                raise ValueError("参考照尺寸已变")
            crop = src.convert("RGB").crop((33,34,119,109))
        im.paste(crop.resize((473,412),Image.Resampling.LANCZOS),(97,183))
        tx(d,660,241,"原图局部    /    照片观察",22,RUST,"b")
        tx(d,660,331,"沿着浅色边缘看",40,INK,"s")
        line(d,[(660,378),(660+465*ease(p),378)],RUST,2)
        wrap(d,660,432,"目光先停在一处圈纹里，找找相交的线。",25,449,INK)
        tx(d,660,574,"同一视角放大    ·    实物身份待核",19,RUST)
    elif m == "comparison":
        # 不取参考照，卡上的每句话逐字取自本镜审核过的对照命题。
        cards = s["comparison"]
        if not 1 <= len(cards) <= 3:
            raise ValueError("对照资料缺失或太多")
        tx(d, 93, 210, "资料对照    /    对照对象与照片中的器物分开看", 22, RUST, "b")
        for i, card in enumerate(cards):
            y = 288 + (26 if len(cards)==1 else 0) + i*(161 if len(cards)==2 else 106)
            tx(d, 95, y, card["id"], 31, RUST, "m")
            tx(d, 163, y, card["source"], 24, INK, "b")
            line(d, [(373, y-22), (373, y+53)], "#b78e62", 3)
            wrap(d, 411, y-5, card["text"], 31 if len(cards)==1 else 26, 749, INK)
        line(d, [(93, 578), (93+1092*ease(p*2), 578)], "#c9beaa", 2)
        tx(d, 95, 607, "资料中的年代、类型和纹样数量不能直接用于照片里的陶罐。", 21, RUST)
    elif m == "inclination":
        ang = 24+24*ease(p)
        a = radians(ang)
        cx, cy, r, out = 427, 390, 159, 893
        v,h = r*cos(a),r*sin(a)
        # 侧视图中圆片投成斜线，轴垂直纸面。量角基线与投影面平行。
        line(d, [(cx,186),(cx,576)],"#b9a996",2)
        line(d, [(out,184),(out,578)],INK,3)
        line(d, [(cx-h,cy+v),(cx+h,cy-v)],RUST,7)
        for u,y in [(cx+h,cy-v),(cx-h,cy+v)]:
            arrow(d,u+4,y,out-2,y,"#417d72")
            dot(d,u,y,6,RUST)
        d.arc((cx-81,cy-81,cx+81,cy+81),-90,-90+ang,fill=RUST,width=3)
        line(d,[(out,cy-v),(out,cy+v)],RUST,8)
        line(d,[(out-18,cy-v),(out-18,cy-v+18),(out,cy-v+18)],INK,2)
        tx(d,137,268,"圆片侧影",26,INK,"b")
        tx(d,137,319,f"示例倾角 {round(ang)}°",22,RUST)
        tx(d,950,270,"投影面",26,INK,"b")
        tx(d,950,390,"投影高度",24,RUST)
        tx(d,650,390,"投影线",23,"#417d72")
        tx(d,640,600,"侧视示意    /    投影线垂直于投影面    ·    角度仅作演示",21,RUST,"","mm")
    elif m in ("pair", "angles"):
        tx(d, 640, 203, "平面圆绕水平轴倾斜    /    正交投影", 24, RUST, "b", "mm")
        cases = [(0,"1"),(60,"1/2")] if m == "pair" else [(0,"1"),(60,"1/2"),(90,"0")]
        for i, (degrees, ratio) in enumerate(cases):
            x, y, r = (390+i*500 if m == "pair" else 267+i*373), 387, 114
            h = round(r*cos(radians(degrees)))
            d.ellipse((x-r,y-r,x+r,y+r),outline="#d1c2aa",width=2)
            line(d,[(x-r-22, y), (x+r+22, y)], "#a7957b",2)
            if h:
                d.ellipse((x-r,y-h,x+r,y+h),outline=RUST,width=6)
                line(d,[(x,y-h),(x,y+h)], INK,3)
            else:
                line(d,[(x-r, y),(x+r, y)], RUST,6)
            tx(d,x,549,f"{degrees}°    h/D = {ratio}",26,INK,"m","mm")
        tx(d,640,604,"水平直径 D 不变    ·    高度 h 逐渐减小    ·    仅为模型演示",21,RUST,"","mm")
    elif m in ("plane", "front", "tilt", "sixty", "cos", "rewind"):
        ang = {
            "plane": 0,
            "front": 0,
            "tilt": 60 * ease(p),
            "sixty": 60,
            "cos": 60 + 18 * ease(p),
            "rewind": 78 * (1 - ease(p)),
        }[m]
        a = cos(radians(ang))
        x = 396
        y = 369
        r = 166
        for i in range(-8, 9):
            for j in range(-7, 8):
                dot(d, x + i * 28, y + j * 28, 1, "#c9beaa")
        d.ellipse((x - r, y - r, x + r, y + r), outline="#d4c3a9", width=2)
        u = r * a
        d.ellipse((x - r, y - u, x + r, y + u), fill="#dfb691", outline=RUST, width=5)
        line(d, [(x - r - 46, y), (x + r + 46, y)], INK)
        line(d, [(x, y - u), (x, y + u)], RUST, 4)
        for i, j in ((r, 0), (-r, 0), (0, u), (0, -u)):
            dot(d, x + i, y + j, 6, INK)
        if m in ("plane", "front"):
            line(
                d,
                [
                    (x + r * cos(v * 0.02 * pi), y + r * sin(v * 0.02 * pi))
                    for v in range(2 + int(98 * ease(p)))
                ],
                INK,
                5,
            )
        tx(d, 396, 576, "水平轴固定    /    正交投影", 20, INK, "", "mm")
        tx(d, 742, 208, "倾角", 23, RUST, "b")
        tx(d, 742, 285, f"{ang:04.1f}°", 68, INK, "m")
        for yy, length, name, col in [(376, 360, "宽", INK), (444, 360 * a, "高", RUST)]:
            tx(d, 742, yy, name, 20, INK)
            line(d, [(796, yy), (1156, yy)], "#d4c3a9", 8)
            line(d, [(796, yy), (796 + length, yy)], col, 8)
        if s.get("illustration") and m in ("plane", "front", "tilt"):
            tx(d, 742, 519, "投影线垂直于画面", 24, INK)
        else:
            tx(d, 742, 519, "h / D  =  |cos θ|", 30, INK, "m")
        tx(d, 742, 570, "模拟参数，不代表实物的测量值", 19, RUST)
    else:
        ref = picture(ROOT / "media/jar/photo.jpg", 510, 446)
        x = 90
        y = 161
        im.paste(ref, (x, y))
        w, h = ref.size

        def point(a, b):
            return x + w * a / 262, y + h * b / 230

        def trace(x0, y0, rx, ry, deg):
            v = radians(deg)
            points = []
            for j in range(2 + round(179 * ease(1.55 * p))):
                a = j * pi / 90
                points.append(
                    point(
                        x0 + rx * cos(a) * cos(v) - ry * sin(a) * sin(v),
                        y0 + ry * sin(a) * cos(v) + rx * cos(a) * sin(v),
                    )
                )
            line(d, points, "#fbd28c", 3)
            dot(d, *points[-1], 5, "#fbd28c")

        if m in ("ears", "return"):
            trace(32, 121, 10, 13, 0)
            trace(230, 122, 11, 13, 0)
            if m == "ears":
                line(d, [point(32, 121), point(32 + 198 * ease(p * 1.3), 121)], GOLD)
        if m in ("hero", "lines", "gaze", "missing", "curve", "return"):
            trace(76, 75, 33, 17, -31)
            trace(180, 76, 34, 18, 32)
        if m in ("neck", "context"):
            trace(131, 16, 35, 8, 0)
        if m == "palette":
            for i, c in enumerate(["#31251d", "#805335", "#b88256"]):
                d.rectangle((702 + 150 * i, 455, 830 + 150 * i, 455 + 80 * ease(p * 2)), fill=c)
        title, sub = {
            "hero": ("两个圈，一个疑问", "画在器身上的形状，和照片里看见的形状，有什么差别？"),
            "neck": ("从口沿到肩部", "顺着外轮廓，从较窄的颈部，一直看到向两侧展开的肩部。"),
            "ears": ("先找水平参照", "固定两个参照点。照片中的位置关系，只适用于这一个视角。"),
            "lines": ("由外向里看", "先辨认深浅相间的边界，再看浅色区域里的交叉线条。"),
            "gaze": ("左右的呼应", "两处浅色区域向不同方向倾斜。它们把视线引向画面的哪里？"),
            "palette": ("疏密与色块", "下方连续的红褐色，衬托出上方密集的线条。以下为示意配色。"),
            "curve": ("曲面还有变化", "平面演示只改变倾角。罐肩的曲率与拍摄透视，都会影响我们看到的轮廓。"),
            "missing": ("看不见的那一面", "背面纹样的组数、形状和排列，需要更多视角才能确认。"),
            "context": ("马家窑文化", "距今约五千至四千年。文化年代只供对照，本件分期仍待展签核实。"),
            "return": ("再换一个角度", "沿展柜慢慢走一圈，留心轮廓和纹样各自的变化。"),
        }.get(m, ("可见范围", "原始照片所示的器物正面。"))
        tx(d, 697, 218, "照片观察     /     " + s["kind"], 21, RUST)
        tx(d, 697, 285, title, 37, INK, "s")
        line(d, [(698, 330), (698 + 430 * ease(p * 1.8), 330)], RUST, 2)
        wrap(d, 697, 373, sub, 23, 455, INK)
        tx(d, 697, 579, "原图 262 × 230    ·    未附藏品编号", 17, RUST)
    return im


def lamp_view(plan, s, p, t):
    im = Image.new("RGB", (W, H), "#102524")
    d = head(im, plan, s, p)
    brass = "#ddb475"
    patina = "#335951"
    dark = "#172b2a"
    # 非测绘的功能图，灯罩开口和粒子均为定性演示。
    txt = s["label"] + s["lines"][0]["text"]
    smoke = any(k in txt for k in ["右臂", "烟", "沉积", "通道", "中空"])
    light = any(k in txt for k in ["光", "明暗", "活动", "灯罩", "开合"])
    metal = any(k in txt for k in ["鎏金", "跪", "造型"])
    rays = int(49 + 56 * (0.5 - 0.5 * cos(2 * pi * p))) if light else 61
    for dx in range(240, 0, -2):
        v = dx / 240
        k = 0.73 * (1 - v) + 0.27
        col = tuple(int(a + (b - a) * k) for a, b in zip((16, 37, 36), (235, 162, 75)))
        line(d, [(330 - dx, 359 - v * rays - 21), (330 - dx, 359 + v * rays + 21)], col, 3)

    # 折线只表示连接关系。
    def poly(points, fill=patina):
        d.polygon(points, fill=fill)
        line(d, points + [points[0]], brass, 3)

    poly([(470, 468), (625, 467), (679, 510), (658, 547), (431, 547), (391, 526), (395, 497)], "#284a44")
    poly(
        [
            (515, 286),
            (564, 272),
            (611, 302),
            (594, 371),
            (622, 454),
            (657, 509),
            (473, 509),
            (497, 424),
            (484, 355),
        ]
    )
    poly([(528, 292), (526, 246), (562, 237), (565, 283)])
    poly(
        [
            (493, 203),
            (514, 180),
            (561, 182),
            (582, 216),
            (560, 253),
            (512, 266),
            (504, 244),
            (489, 237),
            (497, 224),
        ],
        "#b58f61",
    )
    dot(d, 570, 185, 28, "#977143")
    poly([(491, 205), (514, 179), (569, 179), (588, 209), (575, 233), (554, 229), (540, 198)], "#664d32")
    line(d, [(503, 224), (518, 221)], dark, 3)
    poly([(576, 318), (545, 368), (474, 406), (374, 410), (374, 427), (501, 446), (588, 397)])
    tube = [(554, 359), (485, 329), (444, 279), (393, 262), (361, 271)]
    line(d, tube, brass, 52)
    line(d, tube, patina, 46)
    poly([(341, 260), (380, 260), (420, 310), (298, 310)])
    d.rounded_rectangle((297, 311, 418, 408), 10, fill="#6e5839", outline=brass, width=4)
    aperture = 68 + int((rays - 60) * 0.64)
    d.rectangle((298, 316, 298 + aperture, 402), fill="#372e27")
    line(d, [(298 + aperture, 315), (298 + aperture, 403)], brass, 5)
    h = 4 * sin(t * 7)
    poly([(334, 383), (324, 370), (338 + h, 334), (349, 356), (350, 374)], "#ffce70")
    d.rounded_rectangle((282, 404, 431, 420), 7, fill=brass)
    if smoke:
        path = [
            (343, 341),
            (354, 299),
            (365, 278),
            (398, 263),
            (442, 278),
            (485, 329),
            (554, 359),
            (550, 422),
            (569, 478),
        ]
        for i in range(8):
            u = ((t * 0.31 + i * 0.125) % 1) * (len(path) - 1)
            j = int(u)
            r = u - j
            x, y = path[j]
            xx, yy = path[j + 1]
            dot(d, x * (1 - r) + xx * r, y * (1 - r) + yy * r, 4.5, BLUE)
        tag(d, 430, 202, "右臂烟道")
    if light:
        tag(d, 208, 262, "活动灯罩", GOLD)
    tx(d, 384, 584, "功能示意    /    形制、开口和烟尘数量均不按实物比例", 17, MUTE, "", "mm")
    title, sub = (
        ("右臂与灯身", "观察青色标记。部分烟尘可以通过右臂进入中空的灯身。")
        if smoke
        else ("光的方向与明暗", "活动灯罩可以调节光照。光束宽窄仅用于说明变化。")
        if light
        else ("跪坐持灯", "鎏金表面与中空内部，属于不同层次的观察。")
        if metal
        else ("长信宫灯", "铜灯上的“长信”铭文提供了定名线索。")
    )
    if "铭文" in txt:
        tx(d, 190, 244, "长 信", 32, brass, "s", "mm")
        tx(d, 190, 280, "铭文释读", 16, MUTE, "", "mm")
    if "两条路径" in txt or "两个问题" in txt or "向外与向内" in txt:
        title, sub = "光与烟的分岔", "金色表示光束方向，青色表示部分烟尘的可能路径。两者的运动只作示意。"
    if "能测亮度" in txt:
        title, sub = "示意与测量", "光束宽窄的变化只是示意，不代表实测的光照强度。"
    if "局限" in txt or "边界" in txt:
        title, sub = "证据止于何处", "公开介绍说明了结构用途，未给出照度范围或烟尘收集效率。"
    tx(d, 767, 218, "功 能 分 析    /    长 信 宫 灯", 18, brass)
    tx(d, 765, 283, title, 35, PALE, "b")
    line(d, [(766, 329), (766 + 414 * ease(1.65 * p), 329)], brass)
    wrap(d, 766, 379, sub, 25, 423, PALE)
    tx(d, 766, 552, "资料线索   /   " + " · ".join(s["evidence"]), 19, MUTE)
    return im


@lru_cache(3)
def catalog_photo(path, expected):
    import hashlib
    from .settings import Blocked

    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise Blocked("馆藏摄影与已核准的原图摘要不一致")
    return picture(path, 1640, 1420)


def gallery(plan, s, p, pack, folder):
    if s.get("match"):
        from .folio import draw
        return draw(plan, s, p, pack, folder)
    if s.get("view"):
        from .exhibit import draw
        return draw(plan, s, p, pack, folder)
    im = Image.new("RGB", (W, H), "#f5f1e8")
    d = ImageDraw.Draw(im)
    plate = pack["official_photo"]
    original = catalog_photo(folder / "collection.jpg", plate["sha256"])
    idx = s["index"]
    chapter = s["chapter"]
    reverse = idx % 2 == 0
    progress = ease(p)
    x, y, w, h = 55, 62, 650, 524
    mode = (idx - 1) % 4
    if idx == len(plan["shots"]):
        mode = 0
    d.rounded_rectangle((x - 1, y - 1, x + w + 1, y + h + 1), radius=1, fill="#e5e0d4")
    if mode == 0:
        scale = 0.94 + 0.06 * progress
        ref = ImageOps.contain(original, (int(w * scale), int(h * scale)), Image.Resampling.BICUBIC)
        im.paste(ref, (x + (w - ref.width) // 2, y + (h - ref.height) // 2))
    else:
        zoom = 1.08 + 0.1 * (progress if not reverse else 1 - progress)
        ratio = max(w / original.width, h / original.height) * zoom
        a, b = w / ratio, h / ratio
        dx = (original.width - a) * (0.15 + 0.7 * progress if mode == 2 else 0.5)
        dy = (original.height - b) * ({1: 0.12, 2: 0.48, 3: 0.85}[mode] + 0.08 * progress)
        ref = original.resize((w, h), Image.Resampling.BICUBIC, box=(dx, dy, dx + a, dy + b))
        im.paste(ref, (x, y))
    left = 756
    tx(d, left, 84, f"0{chapter + 1}    /    " + s["label"].split(" ·")[0], 21, RUST, "b")
    tx(d, 1224, 84, f"{idx:02} / {len(plan['shots']):02}", 19, "#6c726d", "m", "rm")
    tx(d, left, 165, pack["title"][:14], min(46, 455 // max(1, len(pack["title"][:14]))), INK, "s")
    line(d, [(left, 220), (1224, 220)], "#cabda6", 1)
    line(d, [(left, 220), (left + 468 * progress, 220)], RUST, 3)
    facts = {r["id"]: r for r in pack["approved"]}
    fid = s.get("primary_fact") or s["evidence"][(idx - 1) % len(s["evidence"])]
    tx(d, left, 275, "馆藏记录     " + fid, 19, RUST)
    claim = facts[fid]["claim"]
    wrap(d, left, 337, claim, min(33, max(22, int(sqrt(70000 / len(claim))))), 466, INK, "", 1.52)
    tx(d, left, 561, "图文来源    " + plate["publisher"], 18, "#566459")
    tx(d, 55, 610, "馆藏摄影   /   " + ("全貌" if mode == 0 else "局部"), 17, "#68665e")
    return im


def record(plan, s, p, t, pack, folder):
    if s["motif"] == "collection":
        return gallery(plan, s, p, pack, folder)
    if s["motif"] == "lamp":
        return lamp_view(plan, s, p, t)
    movie = plan["direction"]["style"] == "电影叙事"
    im = Image.new("RGB", (W, H), "#0d1011" if movie else "#ece5d5")
    d = ImageDraw.Draw(im)
    m = s["motif"]
    if m == "credit":
        tx(d, 640, 243, "德林杰手枪     /     FOTH 3224", 32, GOLD, "", "mm")
        tx(d, 640, 328, "资料    美国国家公园管理局     ·     福特剧院", 26, PALE, "", "mm")
        tx(d, 640, 403, "人物、亲缘、戏票与对白均为虚构。场景及物件为 AI 示意。", 22, "#c2c1b8", "", "mm")
        line(d, [(460, 490), (460 + 360 * ease(p * 2), 490)], GOLD)
    elif m == "verdict":
        tx(d, 640, 201, "一 件 物 证 的 去 向", 33, PALE, "s", "mm")
        line(d, [(230, 347), (230 + 820 * ease(p * 1.35), 347)], GOLD)
        for j, (label, caption) in enumerate(
            [("审判", "作为案件物证"), ("1939 — 1940", "长期借展"), ("1942.07.07", "向公众展出")]
        ):
            x = 230 + 410 * j
            if p >= j * 0.285:
                dot(d, x, 347, 7, GOLD)
                tx(d, x, 296, label, 27, GOLD, "", "mm")
                tx(d, x, 403, caption, 30, PALE, "", "mm")
        tx(d, 640, 512, "展出日期与所有权变更须分开考证", 19, "#b7b9b4", "", "mm")
    else:
        d = head(im, plan, s, p, not movie)
        c = PALE if movie else INK
        accent = GOLD if movie else RUST
        facts = [f for f in pack["approved"] if f["id"] in s["evidence"]]
        fact = facts[0] if facts else None
        x = 89
        if s["visual"] == "photo":
            ref = picture(folder / "input.jpg", 472, 360)
            im.paste(ref, (82 + (472 - ref.width) // 2, 169 + (360 - ref.height) // 2))
            tx(d, 315, 567, "用户提供的参考图，身份未核实", 18, accent, "", "mm")
            x = 600
        elif s["visual"] == "diagram":
            for i, f in enumerate(facts[:4]):
                y = 215 + i * 94
                if i:
                    line(d, [(215, y - 72), (215, y - 38)], accent)
                dot(d, 215, y, 29 + ease(p * 2) * 8, accent)
                tx(d, 215, y, f["id"], 20, PALE if not movie else INK, "b", "mm")
                tx(d, 284, y, f["angle"], 22, c)
            x = 492
        tx(d, x, 220, pack["title"][:21], 23, accent)
        line(d, [(x, 262), (x + (1180 - x) * ease(p * 1.35), 262)], accent)
        claim = fact["claim"] if fact else s["lines"][0]["text"]
        width = 1165 - x
        size = min(38, max(20, int(sqrt(155 * width / max(1, len(claim))))))
        wrap(d, x, 307, claim, size, width, c, "s", 1.42)
        if fact:
            tx(
                d,
                x,
                574,
                pack["sources"][fact["source"]]["publisher"][:32] + "   /   " + fact["kind"],
                19,
                accent,
            )
    return im
