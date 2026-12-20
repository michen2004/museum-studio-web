"""根据镜头、情绪和场所合成弦乐与必要的拟音。逐帧对齐，保留人物之间的沉默。"""

import re
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.ndimage import maximum_filter1d, uniform_filter1d
import soundfile as sf
from ..audio import R
from .control import identity


def clock(seconds):
    return np.arange(round(seconds * R), dtype="float32") / R


def layer(plan, mono):
    size = len(mono)
    out = np.zeros((size, 2), "f")
    gen = np.random.default_rng(int(identity(plan["title"], plan["theme"])[:8], 16))

    def put(at, x, v, p=0.0):
        start = max(0, round(at * R))
        n = min(size - start, len(x))
        if n <= 0:
            return
        out[start : start + n] += x[:n, None] * np.sqrt([1 - p, 1 + p]) * v

    def noise(t, lo, hi):
        x = sosfilt(butter(2, (lo, hi), fs=R, btype="bandpass", output="sos"), gen.normal(size=len(t)))
        return x / max(x.std(), 1e-8)

    def pluck(at, f, vol):
        t = clock(5.5)
        phase = 2 * np.pi * f * (t + 0.00056 * (1 - np.exp(-t * 19)))
        y = sum(
            v * np.sin((i + 1) * phase * (1 + 0.000021 * i * i)) * np.exp(-(0.7 + 0.25 * i) * t)
            for i, v in enumerate([0.85, 0.52, 0.18, 0.21, 0.08, 0.052, 0.02])
        )
        y += noise(t, 500, 3100) * np.exp(-78 * t) * 0.086
        put(at, y * np.minimum(t * 164, 1) * np.minimum(1, (5.5 - t) * 4), vol, gen.uniform(-0.4, 0.4))

    def bow(at, f, d, v):
        t = clock(d)
        for direction in [-1, 1]:
            phase = 2 * np.pi * f * (t * (1 + 0.0016 * direction) + 0.00018 * np.sin((25 + direction) * t))
            y = sum(
                w * np.sin((j + 1) * phase + direction * 0.31 * j)
                for j, w in enumerate([0.88, 0.44, 0.21, 0.115, 0.047])
            )
            put(at, y * np.maximum(0, np.sin(np.pi * t / d)) ** 1.35, v, direction * 0.5)

    motif = gen.choice([146.83, 130.81, 164.81, 110.0])
    intervals = [1, 1.4983, 1.7818, 1.4983, 1.1892, 0.8909]
    pluck(0.48, motif, 0.053)
    pluck(2.64, motif * 1.498, 0.025)
    cues = []
    for i, s in enumerate(plan["shots"][:-1]):
        at = s["start"] / 24
        duration = s["frames"] / 24
        desc = s["sound"] + " " + s["motif"]
        muted = bool(re.search("沉默|无声|寂静|屏息|静默", s["sound"]))
        tension = bool(re.search("焦急|慌|急切|担心|惊|不安|紧张|害怕|愤", s["emotion"]))
        f = motif * intervals[(4 if tension else i) % len(intervals)]
        t = clock(duration + 0.36)
        env = np.minimum(1, np.minimum(t, duration + 0.36 - t) * 5)
        effects = []
        if s.get("plate") == "meet":
            u = clock(0.46)
            hit = sum(
                amp * np.sin(2 * np.pi * freq * u) * np.exp(-decay * u)
                for freq, amp, decay in [(743, 1, 20), (1954, 0.54, 12), (3653, 0.21, 45)]
            )
            put(at + 0.72 * duration, hit, 0.045, 0)
            effects.append("验合时铜声")
        for direction in (-1, 1):
            put(at - 0.18, noise(t, 75, 342) * env, 0.0029, direction * 0.83)
            if "雨" in desc or "水声" in desc:
                put(at - 0.17, noise(t, 690, 6200) * env, 0.0052, direction * 0.78)
                effects.append("雨水")
                for k in range(int(20 * duration)):
                    u = clock(0.05)
                    put(
                        at + gen.uniform(0, duration),
                        gen.normal(size=len(u)) * np.exp(-u * 150) * np.minimum(3000 * u, 1),
                        0.008,
                        gen.uniform(-0.95, 0.95),
                    )
            if "风" in desc:
                put(
                    at - 0.15,
                    noise(t, 130, 730) * env * (1 + 0.34 * np.sin(t * 2.1)),
                    0.0034,
                    direction * 0.84,
                )
                effects.append("风")
        if not muted and re.search("衣|布|拂|纸|摩擦|窸窣|袖|触", desc):
            u = clock(0.52)
            put(
                at + duration * 0.38,
                noise(u, 530, 2350) * np.sin(u * np.pi / 0.52) ** 2 * (1 + 0.33 * np.sin(47 * u)),
                0.0048,
                0.26,
            )
            effects.append("轻擦")
        if not muted and re.search("碰|木|笔|落地|敲|脚步", desc):
            u = clock(0.19)
            put(
                at + 0.43,
                (np.sin(1510 * u) + 0.42 * np.sin(2650 * u) + 0.22 * noise(u, 500, 2900)) * np.exp(-32 * u),
                0.021,
                -0.24,
            )
            effects.append("轻碰")
        if not muted:
            bow(at + 0.04, f * 0.5, duration + 1.74, 0.0078 if tension else 0.0064)
            if i % 3 == 1 or not s["actor"]:
                pluck(at + duration - 0.55, f, 0.026)
        cues.append(
            dict(
                index=s["index"],
                instruction=s["sound"],
                foley=sorted(set(effects)),
                music="留白" if muted else "低弦与拨弦",
            )
        )
    end = plan["duration"]
    pluck(end - 5.6, motif * 1.498, 0.03)
    pluck(end - 4.07, motif, 0.047)
    bow(end - 8, motif * 0.5, 7.8, 0.011)
    speech = mono[:, None] * np.ones((1, 2), "f")
    duck = np.clip(uniform_filter1d(maximum_filter1d(np.abs(mono), 5800), 9400) * 3, 0, 1)
    for ch in range(2):
        t = clock(0.56)
        impulse = noise(t, 160, 4200) * np.exp(-t * 11) * (t > 0.022)
        impulse /= np.sqrt((impulse**2).sum())
        speech[:, ch] += fftconvolve(mono, impulse.astype("f"))[:size] * 0.064
    y = np.tanh((speech + out * (1 - 0.43 * duck[:, None])) * 1.35)
    y[-2 * R :] *= np.linspace(1, 0, 2 * R)[:, None]
    return y, cues


def mix(ledger, plan):
    from ..settings import save

    mono, r = sf.read(ledger.folder / "audition.wav", dtype="float32")
    assert r == R and len(mono) == plan["duration"] * R
    out, cues = layer(plan, mono)
    sf.write(ledger.work / "mix.wav", out, R, subtype="PCM_24")
    save(ledger.folder / "sound.json", cues)
