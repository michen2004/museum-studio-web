import cv2 as cv, numpy as np, onnxruntime as ort, soundfile as sf
from pathlib import Path
from scipy.signal import resample_poly, lfilter, get_window
import imageio_ffmpeg, subprocess as sp

cv.setNumThreads(1)
opts = ort.SessionOptions()
opts.intra_op_num_threads = 3
from .settings import MODELS, ROOT
import os
from functools import lru_cache


@lru_cache(maxsize=1)
def session():
    return ort.InferenceSession(str(MODELS / "lip.onnx"), opts, providers=["CPUExecutionProvider"])


def audio(wav):
    x, r = sf.read(wav)
    x = resample_poly(x, 2, 3)
    x = lfilter([1, -0.97], [1], x)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, (400, 4800)), 800)[::200]
    amp = abs(np.fft.rfft(frames * get_window("hann", 800)))
    mh = lambda h: h / (200 / 3) if h < 1000 else 15 + np.log(h / 1000) * 27 / np.log(6.4)
    m = np.linspace(mh(55), mh(7600), 82)
    hz = np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) * np.log(6.4) / 27))
    diff = np.subtract.outer(hz, np.arange(401) * 20)
    step = np.diff(hz)
    weights = (
        np.maximum(0, np.minimum(-diff[:-2] / step[:-1, None], diff[2:] / step[1:, None]))
        * 2
        / (hz[2:] - hz[:-2])[:, None]
    )
    mel = 20 * np.log10(np.maximum(1e-5, weights @ amp.T)) - 20
    return np.clip((mel + 100) * 0.08 - 4, -4, 4).astype("float32")


def align(row):
    eye1 = row[11:13]
    eye2 = row[13:15]
    eyes = (eye1 + eye2) * 0.5
    chin = row[9:11]
    mouth = (row[5:7] + row[19:21]) * 0.5
    axis = eye2 - eye1
    axis = axis / np.linalg.norm(axis)
    vert = np.array([-axis[1], axis[0]])
    mid = eyes * 0.52 + mouth * 0.48
    h = np.clip((chin - eyes) @ vert * 1.68, 40, 450)
    if row[3] / h < 0.275 or row[3] < 19:
        return
    w = np.clip(row[3] * 1.66, 0.7 * h, 0.99 * h)
    a = np.stack([axis * 96 / w, vert * 96 / h])
    return np.column_stack([a, [48 - a[0] @ mid, 72 - a[1] @ mouth]]).astype(np.float32)


Y, X = np.mgrid[:96, :96]


def correct(raw, wav, destination, smooth=False):
    sess = session()
    exe = Path(os.getenv("MESH_PYTHON", MODELS / "facecheck/Scripts/python.exe"))
    marks_file = destination.with_suffix(".landmarks.npy")
    sp.run(
        [str(exe), str(ROOT / "studio/mesh.py"), str(raw), str(marks_file)]
        + (["--smooth"] if smooth else []),
        cwd=destination.parent,
        env={**os.environ, "MPLCONFIGDIR": str(destination.parent / "mpl")},
        check=True,
        timeout=180,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
    )
    cap = cv.VideoCapture(str(raw))
    marks = np.load(marks_file)
    mel = audio(wav)
    if not len(marks) or np.isfinite(marks[:, 0, 0]).mean() < 0.24:
        raise ValueError("正面人脸跟踪不稳定")
    W, H = [int(cap.get(k)) for k in [3, 4]]
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{W}x{H}",
        "-r",
        "24",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-crf",
        "13",
        "-pix_fmt",
        "yuv420p",
        str(destination),
    ]
    proc = sp.Popen(cmd, stdin=sp.PIPE)
    applied = 0
    for q, obs in enumerate(marks):
        ok, f = cap.read()
        if not ok:
            break
        side = 0
        gain = 1.0
        row = obs[side]
        if np.isfinite(row[0]) and gain > 0:
            mat = align(row)
            if mat is not None:
                face = cv.warpAffine(
                    f, mat, (96, 96), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101
                )
                z = face.astype("float32") / 255
                target = np.concatenate([z, z], axis=2)
                target[48:, :, :3] = 0
                j = int(max(0, q - 1) * 80 / 24)
                m = mel[:, j : j + 16]
                if m.shape[1] == 16:
                    result = (
                        sess.run(
                            None,
                            {
                                "source": m[None, None].copy(),
                                "target": target.transpose(2, 0, 1)[None].copy(),
                            },
                        )[0][0].transpose(1, 2, 0)
                        * 255
                    )
                    src = face.astype("float32")
                    center = mat @ np.r_[0.5 * (row[5:7] + row[19:21]), 1]
                    width = np.clip(np.linalg.norm(mat[:, :2] @ (row[15:17] - row[17:19])) * 0.73, 17, 29)
                    dist = ((X - center[0]) / width) ** 2 + ((Y - 73) / 16.5) ** 2
                    mask = np.clip((1.42 - dist) * 1.6, 0, 1) * np.clip((Y - 56) / 9, 0, 1)
                    ring = (dist > 0.72) & (dist < 1.3)
                    result += np.median((src - result)[ring], axis=0) * 0.84
                    result += 0.5 * (result - cv.GaussianBlur(result, (3, 3), 0.78))
                    inv = cv.invertAffineTransform(mat)
                    rgba = cv.warpAffine(np.dstack([result, mask.astype("float32")]), inv, (W, H))
                    alpha = rgba[:, :, 3:] * gain
                    f = np.clip(f * (1 - alpha) + rgba[:, :, :3] * alpha, 0, 255).astype("uint8")
                    applied += 1
        proc.stdin.write(f.tobytes())
    cap.release()
    proc.stdin.close()
    assert proc.wait() == 0
    return dict(applied=applied, frames=len(marks), ratio=round(applied / len(marks), 3))
