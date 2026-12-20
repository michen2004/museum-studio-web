"""档案片的多种观察方式，仅从核准摄影等比取景、提取轮廓或显示核准文字。"""

from functools import lru_cache
import re
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from .art import W, H, tx, wrap, ease, catalog_photo

PAPER = "#f6f1e8"
DARK = "#16282c"
INK = "#1f302f"
RUST = "#b44a2b"
AMBER = "#f0bc74"
VIEWS = {
    "扉页": "展开实物全景，片名缓缓浮现",
    "局部对照": "圈定原图取景范围，同步放大至右侧",
    "轮廓显影": "从馆藏摄影逐行提取边缘，再揭示原图",
    "三联细读": "让观众在原图的三个局部之间移动视线",
    "档案摘读": "在实物旁展示本镜核准陈述，逐步划出阅读线",
    "近观": "以宽幅等比取景，从局部逐渐移向相邻细节",
    "回望": "从局部退回全貌，重现开场的主体",
}


def arrange(shots):
    views = []
    for i, s in enumerate(shots):
        text = s["lines"][0]["text"]
        if i == 0:
            view = "扉页"
        elif i == len(shots) - 1:
            view = "回望"
        else:
            prefs = {
                "局部对照": r"手|足|头|眼|耳|臂|身|角|背|腿|纹|肩|表情|口",
                "轮廓显影": r"轮廓|形|线|姿|动作|影|雕|弯|曲",
                "档案摘读": r"记|代|载|墓|出土|书|铭|时代|时常|通常|称为|《",
                "三联细读": r"、|一边|另一|同时|一起|既|之间",
                "近观": r"看|瞧|听|停|笑|望|凝",
            }

            def score(name):
                return (
                    int(name not in views) * 4
                    - views.count(name) * 2
                    + int(bool(re.search(prefs[name], text))) * 2
                    - (6 if name in views[-2:] else 0)
                )

            view = max((v for v in prefs if v != views[-1]), key=score)
        cy = (
            0.31
            if re.search("头|上部|眼|脸|眉|额|嘴|笑|发髻|冠|首", text)
            else (0.74 if re.search("腿|脚|足|下部|底|落地", text) else 0.50)
        )
        s.update(
            view=view,
            focus_y=cy,
            frame=view + " · 馆藏摄影",
            action=VIEWS[view],
            camera="原图等比取景，保留原有朝向",
        )
        views.append(view)
    return views


def fit(pic, box):
    x, y, w, h = box
    a = ImageOps.contain(pic, (w, h), Image.Resampling.BICUBIC)
    return a, (x + (w - a.width) // 2, y + (h - a.height) // 2)


def crop(pic, w, h, zoom, cy, cx=0.5):
    factor = max(w / pic.width, h / pic.height) * zoom
    a, b = w / factor, h / factor
    x = max(0, min(pic.width - a, cx * pic.width - a / 2))
    y = max(0, min(pic.height - b, cy * pic.height - b / 2))
    box = (x, y, min(pic.width, x + a), min(pic.height, y + b))
    return pic.resize((w, h), Image.Resampling.BICUBIC, box=box), box


@lru_cache(3)
def tracing(path, sha):
    pic = catalog_photo(path, sha)
    im, _ = fit(pic, (0, 0, 660, 500))
    gray = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 1)
    edge = cv2.Canny(gray, 28, 78)
    # 原图像素逐点处理，不凭轮廓补画背面。
    ink = ImageOps.colorize(Image.fromarray(edge), DARK, AMBER)
    return im, ink


def draw(plan, s, p, pack, folder):
    plate = pack["official_photo"]
    path = folder / "collection.jpg"
    pic = catalog_photo(path, plate["sha256"])
    view = s["view"]
    t = ease(p)
    cy = s["focus_y"]
    is_dark = view in ("轮廓显影", "三联细读", "回望")
    bg, fg, accent = (DARK, PAPER, AMBER) if is_dark else (PAPER, INK, RUST)
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    idx = s["index"]
    fid = s["primary_fact"]
    title = pack["title"][:18]
    pub = plate["publisher"]
    tx(d, 54, 39, f"{idx:02d}   /   {len(plan['shots']):02d}", 18, accent, "m")
    tx(d, 184, 39, view, 19, fg, "b")
    tx(d, 1226, 39, pub + "   ·   " + fid, 18, fg, "", "rm")
    d.line((54, 72, 1226, 72), "#546265" if is_dark else "#d6cbb9", 1)
    d.line((54, 71, 54 + 1172 * t, 71), accent, 3)
    if view in ("扉页", "回望"):
        last = view == "回望"
        w = 660
        h = 524
        scale = 0.93 + 0.07 * t if not last else 1.26 - 0.26 * t
        ref, pos = fit(pic, (0, 0, int(w * scale), int(h * scale)))
        window = Image.new("RGB", (w, h), bg)
        window.paste(ref, ((w - ref.width) // 2, (h - ref.height) // 2))
        im.paste(window, (54 if last else 566, 88))
        x = 760 if last else 77
        tx(d, x, 190, "馆 藏 细 读" if not last else "回 到 实 物", 20, accent, "b")
        size = min(70, 450 // min(9, len(title)))
        wrap(d, x, 279 + int(12 * (1 - t)), title, size, 459, fg, "s", 1.25)
        d.rectangle((x, 473, x + int(45 + 106 * t), 478), fill=accent)
        tx(d, x, 525, pub + "  /  馆藏摄影", 19, fg)
    elif view == "局部对照":
        small, (x, y) = fit(pic, (52, 101, 466, 468))
        im.paste(small, (x, y))
        big, box = crop(pic, 634, 492, 1.48 + 0.27 * t, cy + 0.06 * (t - 0.5))
        xx, yy, xe, ye = [
            int(x + a * small.width / pic.width)
            if j % 2 == 0
            else int(y + a * small.height / pic.height)
            for j, a in enumerate(box)
        ]
        d.rectangle((xx, yy, xe, ye), outline=accent, width=3)
        d.line((xe, yy, 592, 98), accent, 1)
        d.line((xe, ye, 592, 590), accent, 1)
        im.paste(big, (592, 98))
        tx(d, 55, 599, "全貌    /    取景范围", 17, fg)
    elif view == "三联细读":
        for i, (v, c) in enumerate([(0.29, 0.49), (0.50, 0.5), (0.69, 0.5)]):
            x = 54 + i * 398
            q = ease((p - i * 0.16) * 1.55)
            tile, _ = crop(pic, 376, 440, 1.52 + 0.18 * q, v, c + (0.5 - q) * 0.09)
            im.paste(tile, (x, 119))
            d.rectangle((x, 97, x + int(375 * q), 100), fill=accent)
            tx(
                d,
                x,
                590,
                ("I", "II", "III")[i] + "     " + ("上部", "中段", "下部")[i],
                18,
                fg,
            )
    elif view == "轮廓显影":
        ref, outline = tracing(path, plate["sha256"])
        x = 660 - ref.width // 2
        y = 350 - ref.height // 2
        cut = round(ref.height * ease(p * 1.65))
        color = round(ref.height * ease((p - 0.44) * 1.8))
        if cut:
            im.paste(outline.crop((0, 0, ref.width, cut)), (x, y))
        if color:
            im.paste(ref.crop((0, 0, ref.width, color)), (x, y))
        scan = color if color else cut
        d.line((x - 18, y + scan, x + ref.width + 18, y + scan), accent, 2)
        tx(d, 56, 156, "影 像 分 析", 18, accent, "b")
        tx(d, 54, 230, "轮廓" if color < ref.height // 2 else "原貌", 50, fg, "s")
        tx(d, 54, 568, "摄影边缘提取", 18, fg)
        tx(d, 54, 598, "非实物拓片", 16, AMBER)
    elif view == "档案摘读":
        claim = next(f["claim"] for f in pack["approved"] if f["id"] == fid)
        ref, xy = fit(pic, (786, 104, 437, 468))
        im.paste(ref, xy)
        tx(d, 68, 151, "馆藏记录    /    " + fid, 22, accent, "b")
        size = next(
            (
                n
                for n in (42, 38, 34, 30, 26, 23, 20, 17, 14)
                if (len(claim) // (625 // n) + 1) * n * 1.42 < 362
            ),
            13,
        )
        wrap(d, 68, 230, claim, size, 640, fg, "s", 1.42)
        d.rectangle((68, 585, 68 + int(634 * t), 588), fill=accent)
    else:
        close, _ = crop(pic, 1172, 467, 1.03 + 0.15 * t, cy + 0.2 * (t - 0.5))
        im.paste(close, (54, 97))
        tx(d, 54, 596, "馆藏摄影     /     局部", 18, fg)
        tx(d, 1226, 596, title, 19, accent, "s", "rm")
    # 统一给字幕留出浅色安全区。
    d.rectangle((0, 629, W, H), fill=PAPER)
    return im
