"""本机语音生成、回听、重录、对白定时与试听文件。"""

from __future__ import annotations
import os, threading, subprocess, queue, json, contextlib, re, math
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, sosfilt, resample_poly
from pypinyin import lazy_pinyin
from ..audio import R, stretch
from ..settings import save
from .control import equipment


class StudioVoice:
    """不拼接命令行或在 TTS 子进程中继承 API 密钥。"""

    def __init__(self, work):
        self.work = work
        self.proc = None

    def start(self):
        model, exe, _, _ = equipment()
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.endswith(("_KEY", "_TOKEN")) and k not in ("PYTHONPATH", "PYTHONHOME")
        }
        env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        with (self.work / "voice-model.log").open("ab") as errors:
            p = subprocess.Popen(
                [
                    str(exe.resolve()),
                    "-u",
                    str(Path(__file__).with_name("tts_worker.py")),
                    str(model.resolve()),
                ],
                cwd=self.work,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
                text=True,
                encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        self.proc = p
        q = self.q = queue.Queue()

        def read():
            for s in p.stdout:
                if s.startswith("STUDIO_"):
                    q.put(s.strip())
            q.put("CLOSED")

        threading.Thread(target=read, daemon=True).start()

    def speak(self, file, **args):
        if self.proc is None or self.proc.poll() is not None:
            self.start()
        self.proc.stdin.write(json.dumps(dict(args, filename=file.name), ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        try:
            reply = self.q.get(timeout=300)
        except queue.Empty:
            self.close()
            raise RuntimeError("配音超时")
        if reply != "STUDIO_OK":
            raise RuntimeError("配音进程异常")

    def close(self):
        p = self.proc
        if not p:
            return
        with contextlib.suppress(OSError):
            p.stdin.close()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(timeout=12)
        self.proc = None


def syllables(s):
    s = re.sub("儿([。！？，、 ]|$)", r"\1", s)
    return [x for x in lazy_pinyin(re.sub("[^一-鿿]", "", s)) if x.isalpha()]


def similarity(ref, said):
    a, b = syllables(ref), syllables(said)
    return round(SequenceMatcher(None, a, b, autojunk=False).ratio(), 3) if a and b else 0.0


def voice_range(x):
    """以有声帧基频的分位距测量语调起伏，避免单个噪声峰误导。"""
    hz = []
    for k in range(0, len(x) - 1200, 480):
        v = x[k : k + 1200]
        if v.std() < 0.018:
            continue
        v = (v - v.mean()) * np.hanning(len(v))
        cc = np.correlate(v, v, "full")[1199:]
        lag = int(np.argmax(cc[60:342]) + 60)
        if cc[lag] > 0.32 * cc[0]:
            hz.append(R / lag)
    if len(hz) < 4:
        return 0.0
    return round(float(12 * np.log2(np.percentile(hz, 85) / np.percentile(hz, 15))), 2)


def trim(x):
    if len(x) < 600:
        return x
    above = np.flatnonzero(uniform_filter1d(np.abs(x), 200) > max(0.0016, np.max(np.abs(x)) * 0.006))
    return x[max(0, above[0] - 1500) : above[-1] + 1700] if len(above) else x[:0]


def audio_qa(x, ref, seconds, recognize, tone=""):
    issues = []
    n = len(syllables(ref))
    if not np.isfinite(x).all() or len(x) < R * 0.24 or float(np.std(x)) < 0.004:
        return dict(asr="", match=0, score=0), ["无声或音频损坏"]
    # 听写器对专有名词允许同音，数字和人名仍保留原剧本。
    uttered = recognize(x)
    score = similarity(ref, uttered)
    length = len(x) / R
    span = voice_range(x)
    peak = float((np.abs(x) > 0.996).mean())
    floor = 0.80 if n >= 9 else (0.74 if n >= 6 else 0.72)
    if score < floor:
        issues.append("听写与剧本不符")
    if peak > 0.002:
        issues.append("削波失真")
    if length > seconds * 1.28:
        issues.append("台词过长")
    if n / length > 8.6 or length < 0.57:
        issues.append("语速过快或尾字残缺")
    pause = float(np.mean(uniform_filter1d(abs(x), 1000) < 0.003))
    deliberate = bool(re.search("轻|颤|慢|停|换气|哽咽|念|虚|缓", tone))
    if n / length < (0.82 if deliberate or n <= 5 else 1.12) or pause > (0.69 if deliberate else 0.57):
        issues.append("异常停顿或重复")
    if n >= 7 and span < 1.25:
        issues.append("缺少语调变化")
    return dict(
        asr=uttered,
        match=score,
        seconds=round(length, 3),
        pitch_span=span,
        clip_ratio=round(peak, 5),
        score=round(100 * (0.80 * score + 0.12 * min(1, span / 6) + 0.08 * min(1, length / seconds * 1.6))),
    ), issues


class Ear:
    def __init__(self):
        import sherpa_onnx

        path = equipment()[2]
        self.model = sherpa_onnx.OfflineRecognizer.from_zipformer_ctc(
            str(path / "model.int8.onnx"), str(path / "tokens.txt"), num_threads=2
        )

    def __call__(self, x):
        stream = self.model.create_stream()
        stream.accept_waveform(16000, np.pad(resample_poly(x, 2, 3), (2780, 4600)).astype("float32"))
        self.model.decode_stream(stream)
        return stream.result.text


def sayable(s, ix):
    pronunciations = {"睡虎地": "睡虎第", "毋恙": "无恙", "母无恙": "母，无恙", "一行字": "一航字"}
    for k, v in pronunciations.items():
        s = s.replace(k, v)
    if ix == 1:
        s = s.replace("……", "，").replace("…", "，")
    if ix == 2:
        s = (
            re.sub("[，、…]+", "，", s).strip("，") + "。"
            if s[-1] not in "。！？"
            else s.replace("……", "。")
        )
    return s


def phrasing(actor, shot, ix):
    l = shot["lines"][0]
    mood = shot["emotion"]
    dramatic = (
        "普通话，贴近说话，电影中的真实对白，收住朗诵腔。"
        if shot["actor"]
        else "标准普通话纪录片旁白，词句清楚。"
    )
    if ix == 0:
        return dramatic + actor["voice_note"] + "。" + mood + "。" + l["tone"]
    if ix == 1:
        return (
            "标准普通话，吐字清楚，连贯自然，不拖长，读完每个字。" + actor["voice_note"] + "。" + l["tone"]
        )
    return "普通话清晰自然，每个字都读准，放松说话，不发出多余的感叹声。" + mood


def coach(problems):
    reasons = " ".join(problems)
    actions = []
    if "语调" in reasons:
        actions.append("带着角色的情绪开口，让重音和尾音有明显的高低变化。")
    if "听写" in reasons:
        actions.append("保持普通话，逐词咬清声母韵母，字与字之间连起来，念准末尾的字。")
    if re.search("停顿|过长|加速|超出", reasons):
        actions.append("略加快语速，缩短换气，利落地说完。")
    elif "过快" in reasons:
        actions.append("放慢一点，收尾完整。")
    if "无声" in reasons:
        actions.append("用自然清楚的音量向对方说话。")
    if "削波" in reasons:
        actions.append("把声音放轻，控制音量。")
    return "".join(actions[:2])


def split_performance(line, y, at, index, actor):
    """只在实际停顿附近切字幕，不切开模型的连续表演。"""
    phrase = line["text"]
    units = re.findall(r"[^，。？！、…；]+[，。？！、…；]*", phrase)
    if not units or "".join(units) != phrase:
        units = [phrase]
    pieces = []
    for u in units:
        if (
            pieces
            and (len(syllables(u)) < 4 or len(syllables(pieces[-1])) < 4)
            and len(u) + len(pieces[-1]) <= 17
        ):
            pieces[-1] += u
        else:
            pieces.append(u)
    weights = [max(1, len(syllables(u))) for u in pieces]
    bounds = [0]
    env = uniform_filter1d(np.abs(y), 900)
    for j in range(1, len(pieces)):
        center = int(sum(weights[:j]) / sum(weights) * len(y))
        margin = min(int(0.2 * len(y)), int(0.42 * R))
        a = max(bounds[-1] + int(0.62 * R), center - margin)
        b = min(len(y) - int(0.62 * R) * (len(pieces) - j), center + margin)
        if b <= a:
            return [
                dict(
                    line,
                    index=index,
                    start=round(at, 3),
                    end=round(at + len(y) / R, 3),
                    visible=bool(actor),
                )
            ]
        ids = np.arange(a, b)
        bounds.append(int(ids[np.argmin(env[ids] + abs(ids - center) / max(margin, 1) * 0.009)]))
    bounds.append(len(y))
    return [
        dict(
            line,
            text=u,
            index=index,
            start=round(at + bounds[k] / R, 3),
            end=round(at + bounds[k + 1] / R, 3),
            visible=bool(actor),
        )
        for k, u in enumerate(pieces)
    ]


def record(ledger, plan, shot, engine, ear):
    n = shot["index"]
    total = shot["frames"] * 1000
    seconds = total / R
    line = shot["lines"][0]
    role = plan["cast"].get(
        line["speaker"], dict(voice="Vivian", voice_note="沉静、克制、娓娓道来的成年女声")
    )

    def candidate(file, seed, ix, problems):
        src = file.with_suffix(".raw.wav")
        tone = phrasing(role, shot, ix) + coach(problems)
        if "阳陵" in line["text"]:
            tone += "地名阳陵两字分别发音，清晰读完陵字韵尾再继续。"
        say = sayable(line["text"], ix)
        engine.speak(
            src,
            voice=role["voice"],
            say=say,
            tone=tone,
            seed=seed,
            limit=math.ceil((seconds * 1.32 + 0.55) * 12.5),
            temperature=[0.78, 0.69, 0.74][ix % 3],
        )
        raw, r = sf.read(src)
        if r != R or raw.ndim != 1:
            raise RuntimeError("采样不一致")
        y = trim(raw)
        m, issues = audio_qa(y, line["text"], seconds, ear, tone)
        m.update(voice=role["voice"], text=line["text"], tone=tone, seed=seed, speaker=line["speaker"])
        if len(y) < 600 or not np.isfinite(y).all():
            return m, issues
        y = sosfilt(butter(2, 68, fs=R, btype="highpass", output="sos"), y)
        factor = (
            1.125
            if re.search("老年|年长|五十|六十|七十|花白", role.get("look", ""))
            and role["voice"] == "Serena"
            else 1.027
        )
        y = resample_poly(y, round(factor * 1000), 1000)
        space = seconds - 0.72
        rate = max(0.87, min(1.0, len(y) / (R * space * 0.84)), len(y) / (R * space) * 1.008)
        if rate > 1.33:
            issues.append("需要过度加速")
        if abs(rate - 1) > 0.015 and not issues:
            y = stretch(y, rate)
        rms = np.sqrt(uniform_filter1d(y * y, 2000).clip(0))
        power = np.mean(y[rms > max(0.00001, rms.max() * 0.14)] ** 2) ** 0.5
        y = np.tanh(y * 0.127 / max(0.002, power))
        y *= np.minimum(1, np.arange(len(y)) / 110) * np.minimum(1, np.arange(len(y))[::-1] / 250)
        sf.write(file, y, R)
        m.update(rate=round(rate, 3), duration=round(len(y) / R, 3))
        if len(y) > total - R * 0.43:
            issues.append("时长超出镜头")
        if not issues:
            # 时间拉伸后重新听写，避免把达标录音剪坏。
            heard = ear(y)
            m.update(final_asr=heard, final_match=similarity(line["text"], heard))
            if m["final_match"] < 0.68:
                issues.append("调整语速后听写不符")
        return m, issues

    key = f"voice-{n:02}"
    path = ledger.choose(
        key,
        [line, role, shot["emotion"], total],
        "wav",
        3,
        candidate,
        "voice",
        f"第 {n} 镜 {line['speaker']} 试音与回听",
    )
    y = sf.read(path)[0]
    buf = np.zeros(total)
    offset = int(np.clip((total - len(y)) * 0.39, R * 0.19, R * 1.38))
    buf[offset : offset + len(y)] = y
    return buf, split_performance(line, y, (shot["start"] / 24 + offset / R), n, shot["actor"])


def prepare(ledger, plan, signal, abort):
    voice = StudioVoice(ledger.work)
    parts = []
    tracks = []
    try:
        ear = Ear()
        for shot in plan["shots"]:
            if abort.is_set():
                return None
            i = shot["index"]
            if shot["lines"]:
                buf, cues = record(ledger, plan, shot, voice, ear)
                parts += cues
            else:
                buf = np.zeros(shot["frames"] * 1000)
            path = ledger.work / f"line-{i:02}.wav"
            sf.write(path, buf, R)
            tracks.append(buf)
            signal[i].set()
        sf.write(ledger.work / "dialog.wav", np.concatenate(tracks), R)
        (ledger.work / "dialog.wav").replace(ledger.folder / "audition.wav")
        save(
            ledger.folder / "voices.json",
            dict(
                engine="Qwen3-TTS-12Hz-1.7B-CustomVoice",
                cast={k: v["voice"] for k, v in plan["cast"].items()},
                performance=parts,
                sample_rate=R,
            ),
        )
        return parts
    finally:
        voice.close()
