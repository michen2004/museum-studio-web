"""馆藏摄影与文献对读。审片图和编码使用同一个绘制函数。"""

from PIL import Image, ImageDraw

from .art import INK, RUST, ease, font, tx, wrap
from .atlas import PHOTO, plate

PAPER = "#f5f1e8"
SEA = "#365950"
FINE = "#cbc3ae"


def region(image, box, p):
    # 在像素域向外取整。起幅、落幅和所有中间帧都包含指定细节。
    from math import ceil, floor

    w, h = image.size
    x, y, r, b = box
    pad = max(16, round(max(115, r - x, b - y) * (0.09 + 0.23 * (1 - ease(p)))))
    return (
        max(0, floor((x - pad) * w / 1000)),
        max(0, floor((y - pad) * h / 1000)),
        min(w, ceil((r + pad) * w / 1000)),
        min(h, ceil((b + pad) * h / 1000)),
    )


def fit(canvas, img, rect, progress=1):
    x, y, w, h = rect
    scale = min(w / img.width, h / img.height) * (0.937 + 0.063 * ease(progress))
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    pos = (x + (w - size[0]) // 2, y + (h - size[1]) // 2)
    canvas.paste(img.resize(size, Image.Resampling.BICUBIC), pos)
    return (*pos, *size)


def heading(d, x, y, t, span, size=48):
    while size > 24 and font(size, "s").getlength(t) > span:
        size -= 1
    return wrap(d, x, y, t, size, span, INK, "s", 1.25) * size * 1.25


def draw(plan, s, p, pack, folder):
    im = Image.new("RGB", (1280, 720), PAPER)
    d = ImageDraw.Draw(im)
    m = s["match"]
    plates = {v["id"]: v for v in pack["gallery"]}
    typ = m["layout"]
    a = plates[m["image"]]
    b = plates.get(m["other"])
    main = plate(folder, a)
    tx(d, 58, 43, "%02d  /  %02d" % (s["index"], len(plan["shots"])), 20, SEA, "m")
    tx(d, 203, 42, pack["title"][:24], 22, INK, "s")
    tx(d, 1220, 42, typ + "    ·    " + m["target"], 20, RUST, "", "rm")
    d.line((58, 73, 1222, 73), FINE, 1)
    d.line((58, 615, 1222, 615), FINE, 1)

    def photo(row, rect, progress):
        xy = fit(im, plate(folder, row), rect, progress)
        x, y, w, h = rect
        caption = row["view"] if row["kind"] == PHOTO else row["kind"]
        tx(
            d,
            x + w // 2,
            589,
            caption + "   /   " + row["publisher"][:22],
            18,
            SEA,
            "",
            "mm",
        )
        return xy

    if typ == "三图对读":
        photo(a, (50, 94, 416, 465), p)
        photo(b, (488, 94, 410, 465), 1 - p)
        photo(plates[m["document"]], (920, 94, 305, 465), p)
    elif typ == "视角对照":
        d.line((640, 107, 640, 580), FINE, 1)
        photo(a, (58, 92, 554, 471), p)
        photo(b, (668, 92, 554, 471), 1 - p)
    elif typ == "局部对读":
        x, y, w, h = photo(a, (58, 107, 470, 450), 1)
        crop = region(main, m["box"], p)
        xy = (
            x + crop[0] * w / main.width,
            y + crop[1] * h / main.height,
            x + crop[2] * w / main.width,
            y + crop[3] * h / main.height,
        )
        d.rectangle(xy, outline=PAPER, width=5)
        d.rectangle(xy, outline=RUST, width=3)
        fit(im, main.crop(crop), (560, 92, 662, 471), p)
        tx(d, 888, 589, "同图局部    /    " + m["target"], 19, RUST, "", "mm")
    elif typ == "字形对读":
        d.line((640, 107, 640, 580), FINE, 1)
        photo(a, (94, 90, 500, 473), p)
        photo(b, (690, 90, 500, 473), 1 - p)
    elif typ == "器与铭":
        photo(a, (58, 90, 637, 473), p)
        photo(b, (724, 90, 496, 473), 1 - p)
    elif typ == "图文互证":
        photo(a, (55, 90, 370, 473), p)
        photo(b, (450, 90, 294, 473), 1 - p)
        d.line((765, 132, 765, 537), FINE, 1)
        tx(d, 821, 181, "馆藏记录", 20, SEA)
        d.rectangle((821, 215, 867 + round(70 * ease(p)), 218), fill=RUST)
        end = 280 + heading(d, 821, 280, m["target"], 365, 44)
        wrap(d, 821, end + 17, m["claim"], 27, 360, INK, "s", 1.43)
    else:
        reverse = m.get("reverse", False)
        left = 600 if reverse else 58
        photo(a, (left, 90, 622, 473), p)
        x = 76 if reverse else 730
        y = 166 if len(m["claim"]) > 55 else 206
        tx(d, x, y, "馆藏记录" if m["claim"] else "从实物出发", 20, SEA)
        d.rectangle((x, y + 31, x + 38 + round(60 * ease(p)), y + 34), fill=RUST)
        y += 93
        y += heading(d, x, y, m["target"], 466, 49)
        body = m["claim"] or pack["title"]
        size = 29 if len(body) < 50 else 24
        wrap(d, x, y + 27, body, size, 465, INK, "s", 1.48)
    return im
