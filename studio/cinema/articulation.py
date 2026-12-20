"""口型合成后，再检查有声帧的实际嘴部开合。这里不做逐音素判定。"""

from pathlib import Path
import os
import subprocess
import numpy as np
from .control import equipment
from ..settings import ROOT


def check_motion(mouth, speaking):
    n = len(speaking)
    if len(mouth) < n or np.count_nonzero(speaking) < 4:
        return {}, ["语音区间或视频帧数异常"]
    values = mouth[:n]
    valid = np.isfinite(values) & speaking
    coverage = valid.sum() / speaking.sum()
    if coverage < 0.76:
        return dict(mouth_coverage=round(float(coverage), 3)), ["校正后发声时嘴部跟踪中断"]
    a, b = np.percentile(values[valid], [10, 90])
    quiet = values[np.isfinite(values) & ~speaking]
    info = dict(
        mouth_coverage=round(float(coverage), 3),
        mouth_variation=round(float(b - a), 4),
        speaking_opening=round(float(b), 4),
    )
    if len(quiet) > 5:
        info["quiet_opening"] = round(float(np.median(quiet)), 4)
    issues = []
    if b < 0.025 or b - a < 0.012:
        issues.append("发声期间嘴唇几乎没有开合")
    return info, issues


def after_sync(path, speaking):
    destination = Path(path).with_suffix(".final-mouth.npy")
    try:
        subprocess.run(
            [str(equipment()[3]), str(ROOT / "studio/mesh.py"), str(path), str(destination), "--smooth"],
            check=True,
            timeout=110,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "MPLCONFIGDIR": str(destination.parent / "mpl")},
        )
    except subprocess.SubprocessError as e:
        raise RuntimeError("口型复查进程未完成") from e
    mouth = np.load(destination)[:, 0, 2]
    return check_motion(mouth, speaking)
