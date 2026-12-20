"""实物微距镜头。仅使用校准照片的可见面，刚性平移两侧，不合成未知内构。"""

from functools import lru_cache
import subprocess
import cv2 as cv
import numpy as np
from scipy.interpolate import PchipInterpolator
from ..audio import FF
from ..settings import Blocked
from .tally import PHOTO, SHA, validate

W, H = 1280, 488
# 原片坐标。侧背朝向观众，金篆下方为近侧。沿照片已有接缝，不镜像或旋转铭文。
SEAM = [
    (135, 1534),
    (168, 1478),
    (208, 1447),
    (276, 1431),
    (343, 1428),
    (396, 1447),
    (407, 1462),
    (414, 1587),
    (430, 1604),
    (485, 1622),
    (545, 1614),
    (619, 1595),
    (666, 1579),
    (722, 1522),
    (788, 1459),
    (890, 1396),
    (986, 1361),
    (1088, 1348),
    (1214, 1358),
    (1398, 1381),
    (1618, 1400),
    (1700, 1403),
    (1821, 1391),
    (1940, 1359),
    (2021, 1319),
    (2114, 1242),
    (2188, 1184),
    (2261, 1148),
    (2370, 1125),
    (2470, 1129),
    (2580, 1148),
    (2700, 1176),
    (2790, 1226),
]


def smooth(v):
    t = max(0, min(v, 1))
    return t * t * t * (10 + t * (-15 + 6 * t))


def slide(kind, t, take):
    # 固定等比机位；入场只移动近侧，对准时两片从错开的横坐标同时归位。
    progress = t * 0.48 + smooth(t) * 0.52
    if kind == "bring":
        scale = 0.249 - 0.012 * take
        far_x = -232 - 12 * take
        near_x = (268 + 12 * take) * (1 - progress) + (far_x + 64) * progress
        far_y = -76
        near_y = 102 - (80 + 4 * take) * progress
    else:
        progress = 0.26 * t + 0.74 * smooth(t / 0.92)
        scale = 0.287 - 0.012 * take
        far_x = -(220 + 16 * take) * (1 - progress)
        near_x = -far_x
        far_y = -66 + 44 * progress
        near_y = -far_y
    return scale, far_x, (far_y + near_y) / 2, (near_y - far_y) / scale, (near_x - far_x) / scale


def pose(kind, t, take=0):
    u = smooth(t)
    if kind in ("bring", "compare"):
        return slide(kind, t, take)
    if kind == "inspect":
        return (0.64 + 0.044 * t, 291 - 635 * u, 47 - 63 * t, 0, 0)
    if kind == "meet":
        v = 1 - smooth((t - 0.07) / 0.65)
        return (0.313 + 0.052 * t, 17 - 35 * t, 8, 212 * v, 0)
    if kind == "reveal":
        return (0.605 - 0.244 * u - 0.009 * t, -240 * (1 - u), 40 - 41 * u, 0, 0)
    raise Blocked("无实物轨迹")


@lru_cache(1)
def source():
    # 由照片的白色背景求轮廓，浅色金文位于外轮廓内，直接保留。
    pic = cv.imread(str(PHOTO))
    if pic is None or pic.shape != (3002, 3003, 3):
        raise Blocked("实物图尺寸有误")
    gray = cv.cvtColor(pic, cv.COLOR_BGR2GRAY)
    mask = np.zeros_like(gray)
    curves = cv.findContours(np.uint8(gray < 141), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE)[0]
    cv.drawContours(mask, [max(curves, key=cv.contourArea)], 0, 255, -1)
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, cv.getStructuringElement(cv.MORPH_ELLIPSE, (21, 21)))
    # 去除足部下方的投影，只裁背景。
    bottom = [
        (0, 2015),
        (1205, 2015),
        (1341, 2010),
        (1404, 1987),
        (1440, 1936),
        (1478, 1904),
        (1544, 1864),
        (1737, 1844),
        (1874, 1841),
        (1920, 1869),
        (1965, 1940),
        (2037, 1977),
        (2110, 1977),
        (2220, 1964),
        (2470, 1950),
        (2545, 1942),
        (3003, 2000),
    ]
    mask[np.arange(3002)[:, None] > np.interp(np.arange(3003), *zip(*bottom))] = 0
    seam = PchipInterpolator(*zip(*SEAM))(np.clip(np.arange(3003), 135, 2790))
    upper = np.arange(3002)[:, None] < seam

    def sample(a):
        return cv.resize(np.dstack((pic[900:2100], a[900:2100])), (1802, 720), interpolation=cv.INTER_AREA)

    return sample(mask), sample(mask * upper), sample(mask * (~upper))


@lru_cache(1)
def backdrop():
    y, x = np.mgrid[:H, :W]
    rng = np.random.default_rng(190)
    tex = sum(
        cv.resize(rng.normal(size=(n, m)).astype("f"), (W, H), interpolation=cv.INTER_CUBIC) * a
        for n, m, a in [(18, 4, 1.6), (160, 6, 2), (436, 28, 1.6), (488, 1280, 1)]
    )
    gain = 9 + 36 * np.exp(-(((x - 435) / 681) ** 2) - ((y - 162) / 338) ** 2) + tex
    return np.uint8(np.clip(gain[:, :, None] * [0.60, 0.81, 1.03], 1, 255))


def frame(kind, t, take=0):
    scale, dx, dy, gap, shift = pose(kind, t, take)
    if take and kind not in ("bring", "compare"):
        # 重拍只调整光学取景与展距，接缝和合拢时刻保持原值。
        scale *= 1 - 0.045 * take
        gap *= 1 + 0.13 * take
        shift *= 1 + 0.24 * take
        dx += take * 7 * (2 * t - 1)
    whole, far, near = source()
    c = backdrop().copy()

    def expose(im, ox, oy):
        a = scale / 0.6
        matrix = np.array([[a, 0, W / 2 + dx + ox - 901 * a], [0, a, H / 2 + dy + oy - 360 * a]], "f")
        tile = cv.warpAffine(im, matrix, (W, H), flags=cv.INTER_LINEAR)
        mask = tile[:, :, 3]
        shadow = cv.resize(cv.GaussianBlur(cv.resize(mask, (320, 122)), (15, 15), 3), (W, H))
        c[8:] = np.uint8(c[8:] * (1 - shadow[:-8, :, None] * (0.67 / 255)))
        cv.copyTo(tile[:, :, :3], np.uint8(mask >= 140), c)

    if gap > 0.4:
        expose(far, 0, -scale * gap / 2)
        expose(near, scale * shift, scale * gap / 2)
    else:
        expose(whole, 0, 0)
    return c


def render(path, s, take=0):
    validate()
    args = [
        FF,
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1280x488",
        "-r",
        "24",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-crf",
        "14",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for k in range(s["frames"]):
            proc.stdin.write(frame(s["plate"], k / (s["frames"] - 1), take))
    if proc.returncode:
        raise RuntimeError("实物镜头编码失败")


def track_samples(frames):
    """从首张实拍抽帧的下部选取下片纹理，向其余四张匹配。不使用预定位置。"""
    sample = [cv.cvtColor(f, cv.COLOR_BGR2GRAY) for f in frames]
    h, w = sample[0].shape
    y, x = np.where(sample[0][int(0.54 * h) :] > 125)
    if len(x) < 120:
        return None
    cx = int(np.median(x))
    cy = int(np.median(y)) + int(0.54 * h)
    pp = sample[0][cy - 30 : cy + 30, cx - 72 : cx + 72]
    if pp.shape != (60, 144):
        return None
    result = []
    for f in sample:
        _, cc, _, pt = cv.minMaxLoc(cv.matchTemplate(f, pp, cv.TM_CCOEFF_NORMED))
        if cc < 0.72:
            return None
        result.append(int(pt[0] + 72))
    return result


def prove(path, s, final=False, take=0):
    validate()
    n = s["frames"]
    kind = s["plate"]
    cap = cv.VideoCapture(str(path))
    worst = 0
    travel = []
    pattern = None
    try:
        if final:
            cap.set(1, s["start"])
        for k in range(n):
            ok, im = cap.read()
            if not ok:
                raise Blocked("验合动作解码不完整")
            if final:
                im = im[116:604]
            if im.shape != (H, W, 3):
                raise Blocked("实物画幅被改写")
            if kind in ("bring", "compare") and (k % 6 == 0 or k == n - 1):
                # 以近侧中部铭文作独立模板，在实际解码帧上量取运动，不采用预设终点。
                gray = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
                if pattern is None:
                    sc, x, y, gap, shift = pose(kind, 0, take)
                    cx = round(W / 2 + x + sc * shift)
                    cy = round(H / 2 + y + sc * (gap / 2 + 108))
                    pattern = gray[cy - 28 : cy + 28, cx - 78 : cx + 78].copy()
                _, cc, _, pt = cv.minMaxLoc(cv.matchTemplate(gray, pattern, cv.TM_CCOEFF_NORMED))
                if cc < 0.77:
                    raise Blocked("未能在分合过程中跟踪近侧错金纹理")
                travel.append(pt[0])
            # 检测每帧与规定摄影轨迹的偏差。黑边字幕不进入实物画幅。
            raw = frame(kind, k / (n - 1), take)
            a, b = [
                cv.cvtColor(cv.resize(f, (320, 122), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
                for f in (raw, im)
            ]
            if final and kind == "reveal" and k > n - 14:
                a = cv.convertScaleAbs(a, alpha=(n - k) / 14)
            delta = cv.absdiff(a, b)
            worst = max(worst, float(delta.mean()))
            if worst > 5.5 or np.mean(delta > 34) > 0.018:
                raise Blocked(f"第 {s['index']} 镜第 {k} 帧与国博原图的规定位置不符")
    finally:
        cap.release()
    if kind == "meet" and not (
        pose(kind, 0)[3] > 0 and pose(kind, 0.5)[3] > 0 and pose(kind, 0.75)[3] == pose(kind, 1)[3] == 0
    ):
        raise Blocked("合拢过程缺失")
    measured = {}
    if travel:
        motion = travel[0] - travel[-1]
        if motion < {"bring": 400, "compare": 200}[kind] or max(np.diff(travel)) > 2:
            raise Blocked("实测铭文位移不足或反向，动作未完成")
        measured = dict(travel_px=motion, track_x=travel)
    return dict(source_sha256=SHA, trajectory=kind, verified_frames=n, max_mae=round(worst, 3), **measured)
