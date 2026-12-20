"""按整帧放置音轨，每帧 1000 采样。压缩时间先调整合成器语速，绝不裁掉台词。"""

import re, subprocess
from functools import lru_cache
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt
import imageio_ffmpeg
from .settings import MODELS, ROOT, save, Blocked

R = 24000
FF = imageio_ffmpeg.get_ffmpeg_exe()
VOICES = {
    "讲解员": 15,
    "来访者": 61,
    "安娜": 10,
    "汤姆": 77,
    "引座员": 32,
    "女馆员": 57,
    "男馆员": 71,
}
ACT = {
    "低声": (0.82, 0.83, -0.55),
    "平静": (0.89, 1, 0),
    "感慨": (0.83, 0.94, -0.3),
    "紧张": (1.06, 1.13, 0.9),
    "轻快": (0.96, 1, 0.64),
    "好奇": (0.9, 1, 0.38),
    "坚定": (0.92, 1.03, -0.24),
}


def number(n):
    if len(n) >= 4 or len(n) == 1 or n.startswith("0"):
        return "".join("零一二三四五六七八九"[int(c)] for c in n)
    x = int(n)
    s = ""
    if x >= 100:
        s += number(n[0]) + "百" + ("零" if x % 100 in range(1, 10) else "")
    x %= 100
    if x >= 10:
        s += ("" if x < 20 and not s else number(str(x // 10))) + "十"
    if x % 10:
        s += number(str(x % 10))
    return s


def normalize(s):
    s = re.sub(r"[•‧∙⋅・]", "·", s)
    s = s.replace("°", "度").replace("²", "平方").replace("：", "，").replace("—", "，")
    s = re.sub(
        r"(\d+)[.](\d+)",
        lambda m: number(m[1]) + "点" + "".join(number(v) for v in m[2]),
        s,
    )
    return re.sub(r"\d+", lambda m: number(m[0]), s)


def reading(text,i,base):
    """只调整语音输入，字幕、画面引文及审校仍使用原文。"""
    ch=text[i]
    before,after=text[max(0,i-9):i],text[i+1:i+8]
    if ch=="行" and (
        re.search("[零一二两三四五六七八九十百千几每多末首上下]$",before)
        and (after.startswith(("字","铭","小字","大字","刻","款","题","诗","书法"))
             or re.search("铭文|释文|篆文|文字|排成|金文|题字",before) and
                re.match("[，。；：、！？”一二三四五六七八九十百]|$",after))):
        return ["ㄏ","ㄤ","2"]
    if ch=="朝" and (after.startswith(("歌","夕","霞","阳","晖","露","日","发夕"))
                     or before.endswith("今")
                     or re.search("[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$",before)):
        if not re.search("第[一二三四五六七八九十]$",before):
            return ["ㄓ","ㄠ","1"]
    if ch=="隹" and re.match("[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]",after):
        return ["为","2"]
    return base.copy()


@lru_cache(maxsize=1)
def engine():
    import onnxruntime as ort

    d = MODELS / "kokoro-multi-lang-v1_1"
    if not (d / "model.onnx").is_file():
        raise Blocked("没有找到中文配音模型。请设置 MUSEUM_MODEL_DIR 后重试。")
    lex = {
        a[0]: a[1:]
        for x in (d / "lexicon-zh.txt").read_text("utf8").splitlines()
        if (a := x.split())
    }
    tok = {
        a[0]: int(a[1])
        for x in (d / "tokens.txt").read_text("utf8").splitlines()
        if len(a := x.rsplit(" ", 1)) == 2
    }
    v = np.memmap(d / "voices.bin", dtype="float32", mode="r").reshape(103, 510, 256)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(
        str(d / "model.onnx"), opts, providers=["CPUExecutionProvider"]
    )
    return lex, tok, v, sess


def phones(s):
    lex, tok, _, _ = engine()
    text = normalize(s)
    punc = dict(zip("，。！？…、；", ",.!?…,;"))
    ph = ["_"]
    for i, c in enumerate(text):
        if c in punc:
            ph.append(punc[c])
            continue
        if c in " \n“”‘’《》·（）「」〔〕-.,?!":
            continue
        if c not in lex:
            raise Blocked("配音字典不支持「" + c + "」，请使用中文读法。")
        a = reading(text,i,lex[c])
        prev = text[i - 1] if i else ""
        nex = text[i + 1] if i + 1 < len(text) else ""
        tone = lex.get(nex, [""])[-1]
        if c == "长" and nex not in ("大", "高", "出"):
            a = lex["常"].copy()
        if c == "数" and (prev != "参" and nex not in ("字", "量", "学", "据", "值")):
            a = lex["鼠"].copy()
        if c == "得" and nex in ("担", "看", "算", "把", "有", "靠", "先", "再"):
            a = ["ㄉ", "ㄟ", "3"]
        if c == "为" and nex in ("了", "什"):
            a[-1] = "4"
        if (
            c == "一"
            and tone
            and not (prev in "第零一二三四五六七八九" or nex in "零一二三四五六七八九")
        ):
            a[-1] = "2" if tone == "4" else "4"
        if c == "不" and tone == "4":
            a[-1] = "2"
        if c == "地" and nex in ("方", "点", "面", "址", "理"):
            a = lex["第"].copy()
        if a[-1] == "3" and tone == "3":
            a[-1] = "2"
        ph.extend(a)
    ph.append("_")
    if len(ph) < 4 or len(ph) > 508:
        raise Blocked("请缩短过长台词，或使用中文读音")
    return np.array([[tok[z] if z != "_" else 0 for z in ph]], np.int64)


def stretch(x, rate):
    if abs(rate - 1) < 0.0001:
        return x
    chan = 1 if x.ndim == 1 else x.shape[1]
    cmd = [
        FF,
        "-v",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(R),
        "-ac",
        str(chan),
        "-i",
        "-",
        "-af",
        f"atempo={rate}",
        "-f",
        "f32le",
        "-",
    ]
    buf = subprocess.run(
        cmd,
        input=np.ascontiguousarray(x, "float32").tobytes(),
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    y = np.frombuffer(buf, dtype="float32").copy()
    return y if chan == 1 else y.reshape(-1, chan)


def perform(line, role, max_samples, speed_ratio=1.0):
    ids = phones(line["text"])
    _, _, v, sess = engine()
    sp, vol, pitch = ACT[line["tone"]]
    sp *= speed_ratio
    for _ in range(3):
        y, d = sess.run(
            None,
            {
                "tokens": ids,
                "style": v[role, ids.size - 2][None, :],
                "speed": np.array([sp], np.float32),
            },
        )
        y = y[
            max(0, int(d[0]) - 2) * 600 : len(y) - max(0, int(d[-1]) - 2) * 600
        ].flatten()
        if len(y) <= max_samples:
            break
        sp = min(1.24, sp * len(y) / max_samples * 1.025)
    if len(y) > max_samples:
        if len(y) > 1.26 * max_samples:
            raise Blocked("对白过长，不能在保证清晰度的前提下读完。请缩短台词重试。")
        y = stretch(y, len(y) / max_samples * 1.025)
    if not len(y) or len(y) > max_samples:
        raise Blocked("配音未能在镜头内完整读完")
    y = sosfilt(butter(2, 76, fs=R, btype="high", output="sos"), y)
    t = np.linspace(0, 1, len(y))
    # 轻微语调轮廓，保持时间端点。
    pos = t + (2 ** (pitch / 12) - 1) * np.sin(np.pi * t) / np.pi
    y = np.interp(pos, t, y)
    y *= np.minimum(1, np.arange(len(y)) / 160) * np.minimum(
        1, np.arange(len(y))[::-1] / 420
    )
    y *= np.interp(t, [0, 0.26, 0.8, 1], [0.93, 1.04, 1, 0.88 if pitch <= 0 else 1.06])
    return np.tanh(y * 0.126 / (np.sqrt(np.mean(y**2)) + 0.0001)) * vol


def bed(plan):
    n = R * plan["duration"]
    score = np.zeros((n, 2), "float32")
    rng = np.random.default_rng(114)
    film = plan["direction"]["style"] == "电影叙事"
    seq = [50, 53, 57, 52, 50, 48, 45, 50] if film else [62, 69, 71, 66, 62, 64, 57, 59]

    def add(start, duration, note, gain, decay=0.65, pan=0, noise=0):
        s = round(start * R)
        e = min(n, s + round(duration * R))
        if s >= e:
            return
        t = np.arange(e - s) / R
        env = (
            np.exp(-t * decay)
            * np.minimum(1, t * 50)
            * np.minimum(1, (duration - t) * 3)
        )
        if noise:
            v = sosfilt(
                butter(2, noise, fs=R, output="sos"), rng.standard_normal(len(t))
            )
        else:
            a = 2 * np.pi * 440 * 2 ** ((note - 69) / 12) * t
            v = np.sin(a) + 0.22 * np.sin(a * 2.002) + 0.115 * np.sin(a * 3.008)
        score[s:e] += ((v * env * gain)[:, None] * np.array([1 - pan, 1 + pan])).astype(
            "float32"
        )

    for k in range(0, plan["duration"], 6):
        note = seq[(k // 6) % len(seq)]
        add(k, 8, note - 12, 0.021, 0.385, -0.2)
        add(k + 0.09, 6, note, 0.012, 0.5, 0.25)
        add(k + 3.15, 4, note + 7, 0.009, 0.66, -0.27)
        if not film:
            add(k + 4.62, 3, note + 12, 0.008, 0.83, 0.29)
    for s in plan["shots"]:
        t = s["start"] / 24
        dur = s["frames"] / 24
        if "水" in s["sound"]:
            add(t, dur, 0, 0.021, 0.04, 0.22, 2450)
        if "陶" in s["sound"]:
            add(t, 2, [78, 81, 73, 76][s["index"] % 4], 0.021, 2, 0.21)
        if "脚" in s["sound"]:
            for a in [0.45, 1.06, 1.65]:
                add(t + a, 0.34, 0, 0.17, 11, 0, 430)
        if "纸" in s["sound"]:
            add(t + 0.4, 0.65, 0, 0.021, 3, -0.3, 5200)
        if "木" in s["sound"]:
            add(t + 0.3, 0.76, 69, 0.022, 6, -0.27)
    return score


def archive_timing(shots, seconds, samples, bounds=None):
    """将整帧误差留在停顿里。台词完整落在自己的镜头内，不依赖字数估时。"""
    if not shots or len(samples) != len(shots) or min(samples) <= 0:
        raise Blocked("缺少可测量的旁白音频。")
    frame_counts = [(n + 999) // 1000 for n in samples]
    spare = round(seconds * 24) - sum(frame_counts)
    if spare < len(shots) * 8 or sum(samples) < seconds * R * 0.80:
        raise Blocked(
            f"实测旁白{sum(samples) / R:.1f}秒，无法自然铺满{seconds}秒。按口播预算重写，不要堆叠短句。"
        )
    # 段落转折和片末稍长，同段内让句子紧接。先为每个边界分配停顿。
    weights = (
        [0.67]
        + [
            1.15 if a.get("chapter") != b.get("chapter") else 1.0
            for a, b in zip(shots, shots[1:])
        ]
        + [1.20]
    )
    # 连同合成音自身的前后静音一起分配。先填最短的实际间隙，避免长尾音后再加长停顿。
    edges = [0.0] * len(weights)
    if bounds is not None:
        for i, (start, end) in enumerate(bounds):
            edges[i] += start / 1000
            edges[i + 1] += frame_counts[i] - end / 1000
    gaps = [3] * len(weights)
    for _ in range(spare - sum(gaps)):
        # 优先满足每一处实测停顿上限，之后才考虑章节的相对长短。
        j = min(range(len(weights)), key=lambda i: (
            gaps[i]+edges[i]+1 > 2.45*24, (gaps[i] + edges[i]) / weights[i]))
        gaps[j] += 1
    offsets = []
    pos = 0
    for i, (shot, frames) in enumerate(zip(shots, frame_counts)):
        before = gaps[i] if i == 0 else round(gaps[i] * 0.4)
        after = (
            gaps[i + 1]
            if i == len(shots) - 1
            else gaps[i + 1] - round(gaps[i + 1] * 0.4)
        )
        end = pos + before + frames + after
        shot.update(
            index=i + 1, start=pos, end=end, frames=end - pos, seconds=(end - pos) / 24
        )
        offsets.append(before * 1000)
        pos = end
    return offsets


def voice_bounds(y):
    """按10ms窗测量干声的首尾，有声范围用于检查实际停顿，不切去弱音。"""
    block = R // 100
    data = np.pad(y, (0, (-len(y)) % block)).reshape(-1, block)
    rms = np.sqrt((data**2).mean(axis=1))
    voiced = np.where(rms > max(0.002, float(rms.max()) * 0.025))[0]
    if not len(voiced):
        raise Blocked("配音片段没有可识别的声音。")
    return int(voiced[0]) * block, min(len(y), int(voiced[-1] + 1) * block)


def archive_audio(plan, log):
    shots = plan["shots"]
    seconds = plan["duration"]
    tracks = []
    for i, shot in enumerate(shots, 1):
        line = shot["lines"][0]
        log("voice", f"实测配音 {i}/{len(shots)} · {line['tone']}")
        tracks.append(perform(line, 61, 25 * R))
    raw = sum(map(len, tracks)) / R
    if plan["review"].get("writing") and not 0.78 <= raw / seconds <= 1.02:
        new_speed=max(.90,min(1.09,raw/(seconds*.9)))
        log("voice",f"原声 {raw:.1f} 秒，保留已核剧本，按 {new_speed:.2f} 倍语速自动重录并复测")
        corrected=[perform(s["lines"][0],61,25*R,speed_ratio=new_speed) for s in shots]
        second=sum(map(len,corrected))/R
        if abs(second-seconds*.88)<abs(raw-seconds*.88):
            tracks,raw=corrected,second
    # 主要靠稿件信息量和重新剪辑。只在自然语速区间内微调，不循环、不裁断。
    rate = max(0.88, min(1.12, raw / (seconds * 0.86)))
    if abs(rate - 1) > 0.018:
        tracks = [stretch(y, rate) for y in tracks]
    else:
        rate = 1.0
    bounds = [voice_bounds(y) for y in tracks]
    offsets = archive_timing(shots, seconds, [len(y) for y in tracks], bounds)
    starts = [s["start"] * 1000 + t for s, t in zip(shots, offsets)]
    windows = [
        (start + a, start + b)
        for start, (a, b) in zip(starts, bounds)
    ]
    silences = [(b[0] - a[1]) / R for a, b in zip(windows, windows[1:])]
    longest = max([windows[0][0] / R, seconds - windows[-1][1] / R, *silences])
    if longest > 2.5:
        raise Blocked(
            f"干声边界实测留白最长{longest:.2f}秒，须增加可核实的讲解内容后重录。"
        )
    spoken = sum(map(len, tracks)) / R
    plan["review"]["pace"] = dict(
        raw_seconds=round(raw, 3),
        voice_seconds=round(spoken, 3),
        coverage=round(spoken / seconds, 4),
        tempo=round(rate, 4),
        max_gap=round(longest, 3),
        gaps=[round(x, 3) for x in silences],
        method="按干声首尾测量镜间停顿，含片头片尾；旁白时长含句内停顿",
    )
    log(
        "voice",
        f"按实测配音重新分镜 · 旁白 {spoken:.1f} 秒 · 最长留白 {longest:.2f} 秒",
    )
    return list(zip(tracks, offsets))


def dub(folder, plan, log):
    folder = folder / "audio"
    folder.mkdir(exist_ok=True)
    takes = archive_audio(plan, log) if plan.get("mode") == "馆藏档案纪实" else None
    score = bed(plan)
    cast = {}
    cues = []
    shots = plan["shots"]
    cached = [s for s in shots if "asset" in s]
    if cached:
        x, r = sf.read(ROOT / "media/ford/score.flac", dtype="float32")
        assert r == R
        lo = cached[0]["start"] * 1000
        hi = cached[-1]["end"] * 1000
        x = stretch(x[2 * R : 150 * R], 165 / plan["duration"])
        k = min(len(x), hi - lo)
        f = np.minimum(1, np.arange(k) / 2500) * np.minimum(
            1, np.arange(k)[::-1] / 4300
        )
        score[lo : lo + k] = score[lo : lo + k] * (1 - f[:, None]) + x[:k] * f[:, None]
    for s in shots:
        i = s["index"]
        lo = s["start"] * 1000
        n = s["frames"] * 1000
        if "asset" not in s and s["lines"]:
            l = s["lines"][0]
            name = l["speaker"]
            if name not in cast:
                cast[name] = VOICES.get(
                    name,
                    (
                        71
                        if plan["case"] == "ford"
                        else 15
                        if plan["case"] == "bridge"
                        else 61
                    )
                    if name == "旁白"
                    else [10, 77, 57, 32][len(cast) % 4],
                )
            path = folder / f"{i:03}.wav"
            if takes:
                audio, pos = takes[i - 1]
                cast[name] = 61
            else:
                log("voice", f"配音 {i}/{len(shots)}　{name} · {l['tone']}")
                audio = perform(l, cast[name], n - round(0.40 * R))
                pos = min(int(0.76 * R), int((n - len(audio)) * 0.42))
            l.update(start=pos / R, end=(pos + len(audio)) / R)
            buf = np.zeros(n, "float32")
            buf[pos : pos + len(audio)] = audio
            sf.write(path, buf, R)
            score[lo : lo + n] += buf[:, None] * 1.21
        for l in s["lines"]:
            cues.append(
                dict(
                    index=i,
                    text=l["text"],
                    tone=l["tone"],
                    speaker=l["speaker"],
                    start=lo / R + l["start"],
                    end=min(lo / R + l["end"], (lo + n) / R),
                )
            )
    score[-R:] *= np.linspace(1, 0, R)[:, None]
    score = np.tanh(score * 0.99)
    sf.write(folder / "mix.wav", score, R)
    save(
        folder.parent / "voices.json",
        dict(cast=cast, performance=cues, sample_rate=R, archive_mix=bool(cached)),
    )
    return cues
