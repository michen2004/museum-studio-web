"""逐镜处理。影片只在所有音画与时长检查完成后发布。"""

import hashlib, re, subprocess
import numpy as np
import cv2
from PIL import Image, ImageDraw
from .audio import FF, R, dub
from .settings import ROOT, save, load, Blocked
from .planner import check, documents
from .art import W, H, bridge_view, jar_view, record, tx, font

cv2.setNumThreads(2)


def split_line(text):
    if len(text) <= 22:
        return [text]
    mid = len(text) / 2
    choices = [i + 1 for i, x in enumerate(text) if x in "，。！？…、；" and 5 <= i < len(text) - 5]
    for match in re.finditer(r"[“「‘『][^”」’』]+[”」’』]",text):
        start,end=match.span()
        if end-start<=22:
            choices=[x for x in choices if not start<x<end]
            choices.extend(x for x in (start,end) if 5<=x<=len(text)-5)
    k = min(choices, key=lambda z: abs(z - mid)) if choices else int(mid)
    if abs(k - mid) > 7 and not any(c in text for c in '“「‘『'):
        k = int(mid)
    return split_line(text[:k]) + split_line(text[k:])


def subtitles(folder, plan, cues):
    def fmt(t, ass=False):
        u = 100 if ass else 1000
        v = round(t * u)
        sec = v // u
        return (
            f"0:{sec // 60:02}:{sec % 60:02}.{v % u:02}"
            if ass
            else f"00:{sec // 60:02}:{sec % 60:02},{v % u:03}"
        )

    pre = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: White,Microsoft YaHei,38,&H00F7F6F1,&H0,&H80101316,&H80000000,-1,0,0,0,100,100,1,0,1,1.15,0,2,40,40,38,1
Style: Ink,Microsoft YaHei,38,&H00211914,&H0,&H00DCEBF2,&H0,-1,0,0,0,100,100,1,0,1,0,0,2,40,40,38,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    parts = []
    for i, c in enumerate(cues):
        a = c["start"]
        b = min(c["end"] + 0.11, cues[i + 1]["start"] - 0.02 if i + 1 < len(cues) else plan["duration"])
        s = plan["shots"][c["index"] - 1]
        ink = bool(s.get("match")) or s["visual"] == "jar" or (
            s["visual"] in ("archive", "diagram", "photo")
            and s["motif"] != "lamp"
            and plan["direction"]["style"] != "电影叙事"
        )
        text = re.sub(r"[{}\\\r\n]", "", c["text"])
        pos = a
        for z in split_line(text):
            stop = pos + len(z) / len(text) * (b - a)
            parts.append((pos, stop, z, "Ink" if ink else "White"))
            pos = stop
    if not parts or any(b <= a or b > plan["duration"] + 0.001 for a, b, _, _ in parts):
        raise Blocked("字幕时间无效")
    (folder / "subtitles.srt").write_text(
        "\n".join(f"{i}\n{fmt(a)} --> {fmt(b)}\n{z}\n" for i, (a, b, z, _) in enumerate(parts, 1)),
        encoding="utf-8-sig",
    )
    (folder / "titles.ass").write_text(
        pre
        + "".join(
            f"Dialogue: 0,{fmt(a, True)},{fmt(b, True)},{style},,0,0,0,,{z}\n" for a, b, z, style in parts
        ),
        encoding="utf-8-sig",
    )
    return len(parts)


def path_for(s, folder):
    if "asset" in s:
        return ROOT / "media/ford" / f"s{s['asset']:02}.mp4"
    if s["motif"] == "room":
        return ROOT / "media/ford/room.mp4"
    return folder / "takes" / f"{s['index']:03}.mp4"


def generate(folder, plan, log):
    jobs = [s for s in plan["shots"] if s["visual"] == "h3" and "asset" not in s and s["motif"] != "room"]
    if not jobs:
        return []
    from .comfy import Comfy

    api = Comfy(log)
    root = folder / "takes"
    root.mkdir(exist_ok=True)
    notes = []
    cartoon = plan["direction"]["style"] == "绘本故事"
    look = (
        "cinematic hand painted illustrated storybook, warm gouache, soft contours"
        if cartoon
        else "live action period documentary film still, tungsten practicals, subtle 35mm grain, natural expressions, anamorphic lens"
    )
    for s in jobs:
        i = s["index"]
        line = s["lines"][0]
        acting = line["speaker"] != "旁白"
        who = line["speaker"]
        # 人物只取虚构演员一人。无人物旁白只用空展厅或纸张道具。
        char = (
            f"现代博物馆，单人胸像近景，虚构成年观众{who}。仅一人。人物设定 {s.get('cast', '')}。只画{who}，脸部完整，目光稍偏镜头。"
            if acting
            else "现代空无一人的博物馆，玻璃、旧纸与光影，空展柜特写，没有人物或画像。"
        )
        if not acting:
            cues = s["frame"] + s["action"]
            details = [
                phrase
                for word, phrase in [
                    ("档案", "档案室的纸质卷宗、棉手套和阅览灯"),
                    ("灯", "柔和的暖色展灯折射"),
                    ("玻璃", "穿过玻璃的青灰色倒影"),
                    ("票", "两张并排的旧纸票，纸纤维微距"),
                    ("纹", "模糊的陶器轮廓与纹理"),
                    ("走廊", "展厅的长廊与消失点"),
                    ("剧院", "空荡的剧场座席与帷幕"),
                ]
                if word in cues
            ]
            char += (
                "，".join(details[:2]) or ("昏暗木质陈列厅", "晨光下的展厅门廊", "玻璃内侧的灯光反射")[i % 3]
            )
        key = hashlib.sha256((look + char + str(s["index"] if not acting else "")).encode()).hexdigest()[:8]
        ref = root / (key + ".png")
        if not ref.exists():
            log("still", f"镜头 {i} · 本机生成一致性参考图")
            api.still(
                look
                + ", "
                + char
                + " 空白背景，无字，无名人，无标志。"
                + ("" if acting else "光影与倒影变化。"),
                int(key, 16),
                ref,
            )
        s["reference"] = ref.name
    for s in jobs:
        i = s["index"]
        audio = folder / "audio" / f"{i:03}.wav"
        ref = root / s["reference"]
        l = s["lines"][0]
        acting = l["speaker"] != "旁白"
        motion = (
            l["tone"] + "地说中文，按照音轨开合嘴唇，自然眨眼、呼吸，有连续的表情与手势。" + s["action"]
            if acting
            else "空镜，光线扫过展柜。无人，不出现可辨认的人脸。"
        )
        prompt = (
            look
            + "，现代博物馆，"
            + motion
            + s["camera"]
            + "。保持同一场景，主体外形稳定。禁止画面文字、名人、实际历史人物、字幕或标识。"
        )
        sent = hashlib.sha256(prompt.encode() + audio.read_bytes() + ref.read_bytes()).hexdigest()
        path = path_for(s, folder)
        stamp = path.with_suffix(".sha256")
        if stamp.exists() and path.exists() and stamp.read_text() == sent:
            continue
        log("video", f"镜头 {i} · H3 音频引导，生成连续动作")
        raw = path.with_suffix(".raw.mp4")
        api.film(ref, audio, prompt, s["frames"] / 24, int(sent[:8], 16), raw)
        if acting:
            try:
                from .lips import correct

                result = correct(raw, audio, path)
                notes.append(dict(shot=i, **result))
                if result["ratio"] < 0.5:
                    log("warning", f"镜头 {i} 正面人脸不足，建议人工检查口型")
            except Exception as e:
                notes.append(dict(shot=i, ratio=0, warning=type(e).__name__))
                log("warning", f"镜头 {i} 未用嘴部校正，仅保留音频引导")
                raw.replace(path)
        else:
            raw.replace(path)
        stamp.write_text(sent)
    return notes


def movie_frames(s, folder, plan):
    path = path_for(s, folder)
    cap = cv2.VideoCapture(str(path))
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if count < 2 or not cap.isOpened():
        raise Blocked("镜头不可读取 " + path.name)
    count_needed = round(24 * s["seconds"]) if "asset" in s else s["frames"]
    offset = s.get("offset", 0) + (54 if s.get("asset") == 23 else 0)
    if count + 4 < count_needed + offset and "asset" not in s:
        raise Blocked("镜头帧数不足 " + path.name)
    idx = -1
    frame = None
    matte = Image.new("RGB", (W, H), "black")
    d = ImageDraw.Draw(matte)
    label = s.get("caption") or ("七十七年   /   两张戏票" if s["motif"] == "room" else plan["title"])
    tx(d, 65, 62, label[:42], 23, "#e9d8b6", "")
    tx(
        d,
        1215,
        62,
        "AI 情境重现   ·   人物与对白虚构"
        if s["kind"] == "演绎"
        else "AI 场景示意    /    " + "  ".join(s["evidence"]),
        18,
        "#b5aca0",
        "",
        "rm",
    )
    canvas = np.array(matte)
    try:
        for j in range(s["frames"]):
            q = min(count - 1, max(0, round(j * count_needed / s["frames"]) + offset))
            if idx < q:
                while idx < q:
                    ok, frame = cap.read()
                    if not ok:
                        raise Blocked("视频解码失败 " + path.name)
                    idx += 1
                rgb = cv2.cvtColor(
                    cv2.resize(frame, (W, 488), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB
                )
                canvas[116:604] = rgb
            if s["motif"] == "room":
                im = Image.fromarray(canvas)
                draw = ImageDraw.Draw(im, "RGBA")
                draw.rectangle((0, 116, W, 604), fill=(7, 10, 10, 75))
                alpha = int(255 * min(1, j / 19, (s["frames"] - j) / 16))
                draw.text(
                    (640, 351), "七 十 七 年", font=font(70, "s"), fill=(248, 229, 189, alpha), anchor="mm"
                )
                draw.line((526, 419, 754, 419), fill=(220, 182, 122, alpha), width=2)
                yield im.tobytes()
            else:
                yield canvas.tobytes()
    finally:
        cap.release()


def encode(folder, plan, pack, log):
    cmd = [
        FF,
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1280x720",
        "-r",
        "24",
        "-i",
        "-",
        "-i",
        "audio/mix.wav",
        "-vf",
        "ass=titles.ass",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-threads",
        "5",
        "-crf",
        "17",
        "-preset",
        "veryfast",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "cut.partial.mp4",
    ]
    sent = 0
    with (folder / "encode.log").open("wb") as out:
        proc = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.PIPE, stderr=out)
        try:
            for s in plan["shots"]:
                log("cut", f"合成 {s['index']}/{len(plan['shots'])}　{s['label']}")
                if s["visual"] == "h3":
                    for rgb in movie_frames(s, folder, plan):
                        proc.stdin.write(rgb)
                        sent += 1
                else:
                    for j in range(0, s["frames"], 2):
                        args = (plan, s, j / max(1, s["frames"] - 2), j / 24)
                        pic = (
                            bridge_view(*args)
                            if s["visual"] == "bridge"
                            else jar_view(*args)
                            if s["visual"] == "jar"
                            else record(*args, pack, folder)
                        )
                        buf = pic.tobytes()
                        for _ in range(min(2, s["frames"] - j)):
                            proc.stdin.write(buf)
                            sent += 1
        finally:
            proc.stdin.close()
            code = proc.wait()
    if code or sent != plan["duration"] * 24:
        raise Blocked("合成时长异常，请检查 encode.log")
    return folder / "cut.partial.mp4"


def qc(path, plan, log):
    log("qc", "核对视频帧、音轨、亮度变化和成片时长")
    cap = cv2.VideoCapture(str(path))
    count = int(cap.get(7))
    fps = cap.get(5)
    size = [int(cap.get(i)) for i in (3, 4)]
    ok = count == plan["duration"] * 24 and abs(fps - 24) < 0.01 and size == [1280, 720]
    prev = None
    motion = []
    samples = []
    poster = path.parent / "poster.jpg"
    for j in range(0, count, 24):
        cap.set(1, j + 10)
        good, f = cap.read()
        if not good:
            ok = False
            break
        if j == 24:
            cv2.imwrite(str(poster), f)
        v = cv2.resize(f, (256, 144), interpolation=cv2.INTER_AREA)
        samples.append(float(np.std(v)))
        if prev is not None:
            motion.append(round(float(np.mean(cv2.absdiff(prev, v))), 3))
        prev = v
    cap.release()
    a = subprocess.run(
        [
            FF,
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-f",
            "f32le",
            "-",
        ],
        stdout=subprocess.PIPE,
        check=True,
    )
    pcm = np.frombuffer(a.stdout, "<f4")
    length = len(pcm) / R
    db = round(10 * np.log10(np.mean(pcm**2) + 1e-12), 1)
    if not ok or abs(length - plan["duration"]) > 0.06 or db < -48 or min(samples) < 2:
        raise Blocked("有声成片的时长、帧、画面或音轨异常")
    return dict(
        seconds=count / fps,
        frames=count,
        fps=fps,
        resolution=size,
        audio_seconds=round(length, 3),
        rms_db=float(db),
        min_spatial_std=round(min(samples), 2),
        sampled_changes=sum(v > 0.09 for v in motion),
        samples=len(samples),
        note="自动检查文件规格、抽帧变化和音频能量。语义、发音、形体和逐音素同步须人工复看。",
    )


def render(folder, log, prepared=False):
    plan = load(folder / "plan.json")
    pack = load(folder / "dossier.json")
    check(plan["shots"], pack)
    if plan["review"]["issues"]:
        raise Blocked("仍有审校问题")
    if plan.get("cinema"):
        from .cinema.pipeline import produce
        return produce(folder,plan,pack,log)
    if not prepared:
        cues = dub(folder, plan, log)
        documents(plan, pack, folder)
    else:
        cues = load(folder / "voices.json")["performance"]
    n = subtitles(folder, plan, cues)
    notes = generate(folder, plan, log)
    save(folder / "plan.json", plan)
    path = encode(folder, plan, pack, log)
    report = qc(path, plan, log)
    if plan["review"].get("alignment"):
        from .sight import verify
        report["alignment"] = verify(path, plan, pack, folder)
        log("review", "已核对编码后每镜的首帧、中帧和尾帧")
    report.update(
        subtitles=n,
        shots=len(plan["shots"]),
        lip_checks=notes,
        library_clips=sum("asset" in s for s in plan["shots"]),
    )
    save(folder / "qc.json", report)
    path.replace(folder / "film.mp4")
    return report
