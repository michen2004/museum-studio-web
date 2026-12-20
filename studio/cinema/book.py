"""每个镜头使用本次验收的抽帧。PDF 中的表演说明表述剧作意图。"""

from __future__ import annotations
import os
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor


def tc(seconds):
    c = round(seconds * 100)
    return f"{c // 6000:02}:{c // 100 % 60:02}.{c % 100:02}"


def book(ledger, plan, pack):
    root = Path(os.getenv("MUSEUM_FONTS", "C:/Windows/Fonts"))
    for name, filename in [("regular", "msyh.ttc"), ("bold", "msyhbd.ttc"), ("ink", "simkai.ttf")]:
        if name not in fonts.getRegisteredFontNames():
            fonts.registerFont(TTFont(name, str(root / filename), subfontIndex=0))
    W, H = 960, 654
    out = ledger.work / "script.pdf"
    pdf = canvas.Canvas(str(out), pagesize=(W, H), pageCompression=1)
    pdf.setTitle(plan["title"] + " · 逐镜表演剧本")
    pdf.setAuthor("物证 · 博物馆影片工坊")
    paper = "#f7f4eb"
    bg = "#102a2d"
    gold = "#9c5329"
    grey = "#45625f"
    teal = "#16635b"

    def box(x, y, w, h, c):
        pdf.setFillColor(HexColor(c))
        pdf.rect(x, H - y - h, w, h, stroke=0, fill=1)

    def image(i, x, y, w):
        h = w * 488 / 1280
        pdf.drawImage(str(ledger.work / f"photo-{i:02}.jpg"), x, H - y - h, w, h)

    def write(x, y, txt, z=13, color=bg, face="regular", width=865, rows=1):
        txt = str(txt).strip().replace("\n", " ")
        while True:
            lines = []
            buf = ""
            for c in txt:
                if buf and fonts.stringWidth(buf + c, face, z) > width:
                    lines.append(buf)
                    buf = ""
                buf += c
            if buf:
                lines.append(buf)
            if len(lines) <= rows or z <= 8:
                break
            z -= 0.5
        if len(lines) > rows:
            lines[rows - 1] = lines[rows - 1][:-1] + "…"
        pdf.setFont(face, z)
        pdf.setFillColor(HexColor(color))
        for j, line in enumerate(lines[:rows]):
            pdf.drawString(x, H - y - 1.42 * z * j, line)

    def page(label):
        n = pdf.getPageNumber()
        pdf.bookmarkPage(str(n))
        pdf.addOutlineEntry(label, str(n))
        box(0, 0, W, H, paper)
        write(40, 36, plan["title"] + "    /    逐镜表演剧本", 13, teal, "bold", 494)
        write(604, 36, label, 12, gold, "bold", 310)
        for y in (50, 608):
            box(40, y, 880, 0.84, "#c6c5b9")
        write(40, 633, "画面取自本片。动作与情绪为导演指令，台词时间为成片时码。", 10.8, grey)
        write(878, 633, f"{n:02}", 11, grey)

    fp = next((s["index"] for s in plan["shots"] if s["actor"]), 1)
    box(0, 0, W, H, bg)
    image(fp, 0, 0, W)
    write(42, 410, pack["title"] + "    /    原创微电影", 15, "#e0b48c", width=850)
    write(36, 493, plan["title"], 60, paper, "ink", 654)
    write(44, 551, "表演剧本、分镜与配音设计", 20, paper)
    write(739, 483, tc(plan["duration"])[:5], 40, paper, width=172)
    write(
        743,
        524,
        f"{len(plan['shots'])} 镜    /    {sum(len(s['lines']) for s in plan['shots'])} 段人声",
        14,
        "#e0b48c",
        width=194,
    )
    write(44, 612, "据核准资料创作，演员与对白为 AI 演绎。历史依据见末页。", 13, paper)
    pdf.showPage()
    page("人物与导演阐述")
    write(40, 94, plan["theme"] or plan["direction"]["intent"], 22, bg, "bold", 870, 2)
    write(40, 165, plan["direction"]["method"], 14, grey, width=866, rows=3)
    for i, (name, r) in enumerate(plan["cast"].items()):
        y = 248 + i * 86
        write(40, y, name, 16, gold, "bold", 118)
        write(40, y + 24, r["voice"], 12, grey, width=120)
        write(188, y, r["want"] + "　" + r["voice_note"], 13, bg, width=715, rows=2)
        write(188, y + 40, r["look"], 11, grey, width=715, rows=2)
    pdf.showPage()
    for s in plan["shots"]:
        i = s["index"]
        page(f"{i:02}    /    " + s["label"])
        write(40, 94, f"{i:02}    " + s["label"], 24, bg, "bold", 418)
        write(478, 91, tc(s["start"] / 24) + "   –   " + tc(s["end"] / 24), 15, gold)
        write(718, 91, s["motif"], 12, grey, width=196)
        image(i, 40, 116, 402)
        for j, (tag, content) in enumerate(
            [("摄影", s["camera"]), ("构图", s["frame"]), ("声音", s["sound"])]
        ):
            y = 300 + 62 * j
            write(40, y, tag, 12, teal, "bold")
            write(91, y, content, 12, bg, width=348, rows=3)
        box(40, 481, 402, 106, "#e9e6d9")
        write(
            55,
            507,
            s["kind"] + "   /   " + ("   ".join(s["evidence"]) or "剧情设想"),
            12,
            teal,
            "bold",
            369,
        )
        write(
            55,
            535,
            s.get("caption")
            or (
                "旁白依据上方编号对应的核准材料。"
                if s["kind"] == "史实"
                else "表情、动作、情境与对话为戏剧创作。道具仅作示意。"
            ),
            12,
            bg,
            width=367,
            rows=3,
        )
        write(478, 130, s["emotion"], 16, gold, "bold", 437)
        for n, (tag, beat) in enumerate(zip(["起", "转", "收"], s["beats"])):
            y = 166 + n * 62
            write(478, y, tag, 12, teal, "bold")
            write(509, y, beat, 13, bg, width=406, rows=3)
        box(478, 346, 440, 1, "#c6c5b9")
        ll = s["lines"]
        if ll:
            write(478, 376, ll[0]["speaker"] + "    /    配音表演", 14, teal, "bold")
            write(478, 405, ll[0]["tone"], 12, grey, width=433, rows=3)
            gap = min(42, 132 / max(1, len(ll)))
            for j, c in enumerate(ll):
                y = 469 + gap * j
                write(478, y, tc(c["start"]) + " – " + tc(c["end"]), 10, grey, width=120)
                write(615, y, c["text"], min(15, gap * 0.74), bg, "bold", 300)
        else:
            write(478, 379, "无对白    /    " + s["sound"], 14, grey, width=431, rows=3)
        pdf.showPage()
    facts = pack["approved"]
    for top in range(0, len(facts), 5):
        page("史料与创作边界")
        write(40, 90, pack["title"], 21, bg, "bold", 870)
        write(40, 125, " ".join(pack["limits"]), 12, grey, width=870, rows=4)
        for j, r in enumerate(facts[top : top + 5]):
            y = 217 + 76 * j
            src = pack["sources"].get(r["source"], {})
            box(40, y - 18, 880, 1, "#c6c5b9")
            write(40, y, r["id"], 13, gold, "bold")
            write(96, y, r["claim"], 13, bg, width=546, rows=3)
            write(680, y, src.get("publisher", "资料来源"), 12, teal, "bold", 235)
            write(680, y + 22, src.get("name", ""), 10, grey, width=235, rows=2)
            if src.get("url", "").startswith("https://"):
                pdf.linkURL(src["url"], (673, H - y - 40, 918, H - y + 14), relative=0, thickness=0)
        pdf.showPage()
    pdf.save()
    out.replace(ledger.folder / "script.pdf")
