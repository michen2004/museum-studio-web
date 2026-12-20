"""剪辑、片尾声明、配音脚本、逐句成片核对。"""

from __future__ import annotations
import subprocess
from copy import deepcopy
import cv2 as cv
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw
from ..audio import FF, R
from ..art import font, tx
from ..planner import documents, check
from ..render import subtitles, qc
from ..settings import save, Blocked
from .control import digest
from .score import mix

W, H, Y, C = 1280, 720, 116, 488


def caption(s, size, y, shade="#ede4ce", face="", limit=1160, x=640, anchor="mm"):
    while size > 12 and font(size, face).getlength(s) > limit:
        size -= 1
    return s, size, y, shade, face, x, anchor


def layer(labels):
    img = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(img)
    for t, z, y, shade, face, x, anchor in labels:
        tx(draw, x, y, t, z, shade, face, anchor)
    bounds = img.getbbox()
    if not bounds:
        return None
    left, top, right, bot = bounds
    rgba = np.array(img.crop(bounds))
    return (np.s_[top:bot, left:right], rgba[:, :, 2::-1].copy(), rgba[:, :, 3:].astype("float32") / 255.0)


def stamp(f, sprite, gain=1):
    if not sprite:
        return
    region, colors, alpha = sprite
    a = alpha * gain
    f[region] = f[region] * (1 - a) + colors * a + 0.5


def picture(f):
    # 只裁掉模型画幅与放映画幅之间的差异，避免挤压人脸。
    high, wide = f.shape[:2]
    aspect = W / C
    w = min(wide, round(high * aspect))
    h = min(high, round(wide / aspect))
    y = (high - h) // 2
    x = (wide - w) // 2
    z = cv.resize(f[y : y + h, x : x + w], (W, C), interpolation=cv.INTER_CUBIC)
    return cv.addWeighted(z, 1.25, cv.GaussianBlur(z, (5, 5), 1.1), -0.25, 0)


def cut(ledger, plan, pack):
    folder = ledger.folder
    temp = ledger.work / "picture.partial.mp4"
    cmd = [
        FF,
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1280x720",
        "-r",
        "24",
        "-i",
        "-",
        "-i",
        str(ledger.work / "mix.wav"),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        "ass=titles.ass,scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-color_primaries",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "15.5",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-b:a",
        "192k",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-movflags",
        "+faststart",
        "-metadata",
        "title=" + plan["title"],
        "-metadata",
        "comment=AI 剧情演绎。人物表演与对白为创作，考据见随片资料。",
        str(temp),
    ]
    seen = set()
    n = 0
    images = []
    title = plan["title"]
    with (
        (ledger.work / "encode.log").open("wb") as err,
        subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err, cwd=folder) as enc,
    ):
        try:
            for shot in plan["shots"]:
                i = shot["index"]
                cnt = shot["frames"]
                credit = shot["visual"] == "credit"
                ledger.log("cut", f"剪辑 {i}/{len(plan['shots'])} · {shot['label']}")
                card = (
                    layer(
                        [
                            caption(title, 54, 237, face="s"),
                            caption(pack["title"][:48], 33, 336, "#dfba86", "s"),
                            caption("据核准史料创作，人物表演与对白为剧情演绎。", 24, 434),
                            caption("AI 生成影像与声音     /     资料出处见随片剧本", 19, 487, "#adbab3"),
                        ]
                    )
                    if credit
                    else None
                )
                who = shot["actor"]
                head = (
                    layer(
                        [
                            caption(
                                ("   ".join(title) if len(title) < 8 else title),
                                39,
                                62,
                                face="s",
                                limit=720,
                            ),
                            caption("AI 剧情演绎", 19, 68, "#dec49e", x=1207, anchor="rm"),
                        ]
                    )
                    if i == 1
                    else (
                        layer(
                            [
                                caption(
                                    who if who else "史料摘述   /   情境画面",
                                    23,
                                    75,
                                    "#dfbc8e",
                                    "s",
                                    x=72,
                                    anchor="lm",
                                )
                            ]
                        )
                        if (who and who not in seen) or shot["kind"] == "史实"
                        else None
                    )
                )
                if shot.get("plate"):
                    what = "国博实物原图" if shot["plate"] in ("inspect", "reveal") else "验合示意"
                    head = layer(
                        [
                            caption(
                                "阳陵虎符    /    " + what + "      ·      图源   中国国家博物馆",
                                21,
                                70,
                                "#dfbc8e",
                                "s",
                                x=72,
                                anchor="lm",
                            )
                        ]
                    )
                if who:
                    seen.add(who)
                cap = None if credit else cv.VideoCapture(str(ledger.path(f"video-{i:02}")))
                try:
                    for k in range(cnt):
                        f = np.zeros((H, W, 3), "uint8")
                        if cap is not None:
                            ok, raw = cap.read()
                            if not ok:
                                raise Blocked(f"第 {i} 镜解码不完整")
                            f[Y : Y + C] = picture(raw)
                            if i == 1 and k < 10:
                                f = cv.convertScaleAbs(f, alpha=(k + 1) / 10)
                            if i == len(plan["shots"]) - 1 and k > cnt - 14:
                                f = cv.convertScaleAbs(f, alpha=(cnt - k) / 14)
                            stamp(
                                f,
                                head,
                                min(
                                    1,
                                    (k + 1) / 9,
                                    max(0, ((cnt if shot.get("plate") else min(cnt, 96)) - k) / 10),
                                ),
                            )
                        else:
                            stamp(f, card, min(1, (k + 1) / 7, (cnt - k) / 7))
                        if k == cnt // 2:
                            frame = ledger.work / f"photo-{i:02}.jpg"
                            if not cv.imwrite(str(frame), f[Y : Y + C], [cv.IMWRITE_JPEG_QUALITY, 96]):
                                raise OSError("写入剧照失败")
                            images.append(cv.resize(f[Y : Y + C], (368, 140), interpolation=cv.INTER_AREA))
                        enc.stdin.write(f)
                        n += 1
                finally:
                    if cap is not None:
                        cap.release()
        finally:
            enc.stdin.close()
        if enc.wait() or n != plan["duration"] * 24:
            raise Blocked("编码未完成，保留已验收的镜头。")
    images.extend([np.zeros_like(images[0])] * (-len(images) % 3))
    cv.imwrite(
        str(folder / "contact.jpg"),
        np.vstack([np.hstack(images[j : j + 3]) for j in range(0, len(images), 3)]),
    )
    return temp


def audio_check(path, ledger, cues, duration):
    r = subprocess.run(
        [
            FF,
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-",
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
        capture_output=True,
        check=True,
    )
    y = np.frombuffer(r.stdout, "<f4")
    ref = sf.read(ledger.folder / "audition.wav")[0]
    if abs(len(y) - duration * R) > R * 0.05 or not np.isfinite(y).all():
        raise Blocked("成片音轨损坏")
    scores = []
    end = 0
    for l in cues:
        if not end <= l["start"] < l["end"] <= duration:
            raise Blocked("成片台词时间轴重叠")
        end = l["end"]
        part = slice(round(l["start"] * R), round(end * R))
        cc = float(np.corrcoef(ref[part], y[part])[0, 1])
        if not np.isfinite(cc) or cc < 0.61:
            raise Blocked(f"第 {l['index']} 镜成片对白与验收人声不一致")
        scores.append(cc)
    return dict(checked_lines=len(scores), min_waveform_correlation=round(min(scores), 4), full_decode=True)


def poster(ledger, plan):
    i = next((s["index"] for s in plan["shots"] if s["actor"]), 1)
    f = np.zeros((720, 1280, 3), "uint8")
    f[Y : Y + C] = cv.imread(str(ledger.work / f"photo-{i:02}.jpg"))
    stamp(
        f,
        layer(
            [
                caption(plan["title"], 47, 65, face="s"),
                caption("原 创 微 电 影     /     " + str(plan["duration"]) + " 秒", 20, 658, "#cfb48d"),
            ]
        ),
    )
    cv.imwrite(str(ledger.folder / "poster.jpg"), f)


def deliver(ledger, plan, pack, cues):
    from .book import book
    from .final_review import deferred

    folder = ledger.folder
    from .tally import attest

    attest(plan)
    check(plan["shots"], pack)
    if not cues:
        raise Blocked("缺少验收对白")
    deferred(ledger, plan)
    shots = plan["shots"]
    vids = []
    motion = []
    for i, shot in enumerate(shots[:-1], 1):
        actual = "".join(c["text"] for c in cues if c["index"] == i)
        if actual != "".join(c["text"] for c in shot["lines"]):
            raise Blocked(f"第 {i} 镜台词不完整")
        row = ledger.item(f"video-{i:02}")
        if not row or row["issues"] or digest(ledger.file(row)) != row["sha256"]:
            raise Blocked(f"第 {i} 镜待重新验收")
        if plan.get("provider") in ("auto", "deepseek") and (
            row["metrics"].get("warning")
            or row["metrics"].get("cloud_pass") is not True
            or row["metrics"].get("review_sha256") != row["sha256"]
        ):
            raise Blocked(f"第 {i} 镜缺少对应版本的云端通过报告，停止发布。")
        if shot.get("actor"):
            m = row["metrics"]
            if "mouth_variation" not in m:
                from .articulation import after_sync
                from .vision import sf_active

                ledger.log("review", f"第 {i} 镜 · 复查校正后画面中的口型活动")
                m, faults = after_sync(ledger.file(row), sf_active(ledger.work / f"line-{i:02}.wav"))
                if faults:
                    ledger.data["accepted"].pop(row["key"], None)
                    row.update(accepted=False, issues=faults)
                    save(ledger.journal, ledger.data)
                    raise Blocked(f"第 {i} 镜需要重新校正口型。" + "、".join(faults))
            motion.append(dict(index=i, coverage=m["mouth_coverage"], variation=m["mouth_variation"]))
        vids.append(row)
    if len({r["sha256"] for r in vids}) != len(vids):
        raise Blocked("成片有重复视频")
    # 原始计划保持不变，续作缓存依赖其台词。仅在导出稿中展开表演时码。
    dated = deepcopy(plan)
    for s in dated["shots"]:
        s["lines"] = [l for l in cues if l["index"] == s["index"]]
    sheets = ledger.work / "scripts"
    sheets.mkdir(exist_ok=True)
    documents(dated, pack, sheets)
    for name in ("script.md", "shots.md"):
        (sheets / name).replace(folder / name)
    count = subtitles(folder, plan, cues)
    ledger.log("mix", "根据场景与人物停顿生成弦乐、环境和拟音")
    mix(ledger, plan)
    temp = cut(ledger, plan, pack)
    report = qc(temp, plan, ledger.log)
    if plan.get("artifact_ref"):
        from .plate import prove

        ledger.log("qc", "实物画面按国博原图和预定分合轨迹逐帧比对")
        report["artifact_ref"] = plan["artifact_ref"]
        report["artifact_checks"] = [
            dict(index=s["index"], **prove(temp, s, True, vids[s["index"] - 1]["metrics"]["take"]))
            for s in shots
            if s.get("plate")
        ]
    report.update(audio_check(temp, ledger, cues, plan["duration"]))
    poster(ledger, plan)
    book(ledger, dated, pack)
    entries = ledger.data["entries"]
    report.update(
        shots=len(shots),
        subtitles=count,
        lip_checks=[r["metrics"]["lip"] for r in vids if "lip" in r["metrics"]],
        library_clips=0,
        original_clips=len(vids),
        mouth_checks=motion,
        rejected=sum(not r["accepted"] for r in entries),
        multimodal_shots=sum("DeepSeek" in z["metrics"].get("method", "") for z in vids),
        voice="Qwen3-TTS + 中文离线听写",
        generated_sha256=digest(temp),
        note="演员画幅由本机 H3 输出放大。实物图的投影示意仅覆盖可见表面。自动检查无法证明每个字发音、每帧形体和表演都自然。",
    )
    save(folder / "qc.json", report)
    temp.replace(folder / "film.mp4")
    return report
