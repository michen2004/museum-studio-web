"""检查点只在本任务、相同输入、相同文件摘要下有效。"""

import hashlib, json, threading, time, os, subprocess
from pathlib import Path
from ..settings import MODELS, save, load, Blocked


def identity(*values):
    return hashlib.sha256(
        json.dumps(values, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


def digest(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def equipment():
    root = Path(os.getenv("MOVIE_MODELS", MODELS))
    tts = Path(os.getenv("MOVIE_TTS_ROOT", root / "QwenTTS")).resolve()
    python = Path(os.getenv("MOVIE_TTS_PYTHON", tts.parent / "qenv/Scripts/python.exe")).resolve()
    asr = Path(
        os.getenv(
            "MOVIE_ASR_ROOT",
            next(
                (p for p in root.glob("sherpa-onnx-zipformer-ctc-small-zh-int8*") if p.is_dir()),
                root / "asr",
            ),
        )
    )
    mesh = Path(os.getenv("MESH_PYTHON", MODELS / "facecheck/Scripts/python.exe"))
    return tts, python, asr, mesh


def capabilities():
    t, py, asr, mesh = equipment()
    return dict(
        tts=all(
            f.is_file()
            for f in (
                py,
                t / "config.json",
                t / "model.safetensors",
                t / "speech_tokenizer/config.json",
                t / "speech_tokenizer/model.safetensors",
                t / "vocab.json",
                t / "merges.txt",
            )
        ),
        asr=(asr / "model.int8.onnx").is_file() and (asr / "tokens.txt").is_file(),
        lips=mesh.is_file() and (MODELS / "lip.onnx").is_file(),
    )


def ready():
    missing = [
        s
        for k, s in (
            ("tts", "Qwen3-TTS 与独立 Python"),
            ("asr", "中文听写模型"),
            ("lips", "口型模型与人脸跟踪"),
        )
        if not capabilities()[k]
    ]
    if missing:
        raise Blocked("缺少本地组件 · " + "、".join(missing) + "。配置后可从片库继续。")


class Ledger:
    def __init__(self, folder, log, total):
        self.folder = Path(folder)
        self.journal = self.folder / "reviews.json"
        self.lock = threading.RLock()
        self.log = log
        self.data = (
            load(self.journal)
            if self.journal.is_file()
            else dict(version=1, total=total, entries=[], accepted={})
        )
        self.work = self.folder / "production"
        self.work.mkdir(exist_ok=True)

    def item(self, key):
        ix = self.data["accepted"].get(key)
        return self.data["entries"][ix] if ix is not None else None

    def file(self, row):
        return self.work / row["file"]

    def path(self, key):
        item = self.item(key)
        if not item:
            raise Blocked("缺少验收记录 " + key)
        return self.file(item)

    def report(self, key):
        return self.item(key)["metrics"]

    def record(self, key, tag, trial, file, metrics, issues):
        with self.lock:
            row = dict(
                key=key,
                stamp=tag,
                trial=trial,
                file=file.name,
                metrics=metrics,
                issues=list(issues),
                accepted=not issues,
                at=time.strftime("%H:%M:%S"),
            )
            if file.is_file():
                row["sha256"] = digest(file)
            if not issues:
                self.data["accepted"][key] = len(self.data["entries"])
            self.data["entries"].append(row)
            save(self.journal, self.data)

    def choose(self, key, inputs, ext, limit, make, stage, desc):
        tag = identity("movie-1", inputs)
        with self.lock:
            old = self.item(key)
            if (
                old
                and old["stamp"] == tag
                and self.file(old).is_file()
                and digest(self.file(old)) == old.get("sha256")
            ):
                self.log(stage, desc + " · 沿用本任务已验收结果")
                return self.file(old)
            self.data["accepted"].pop(key, None)
            prior = [r for r in self.data["entries"] if r["key"] == key]
            start = max([r["trial"] for r in prior] + [0])
            issues = prior[-1]["issues"] if prior and prior[-1]["stamp"] == tag else []
        for ix in range(limit):
            trial = ix + start + 1
            file = self.work / f"{key}-{trial:02}.{ext}"
            seed = int(identity(self.folder.name, key, trial, tag)[:8], 16)
            self.log(stage, desc + f" · 第 {trial} 次" + (" · 自动调整" if issues else ""))
            # 技术异常与审美/质量退件分开记录。失败文件不能被当作通过。
            try:
                metrics, issues = make(file, seed, ix, issues)
                if not file.is_file() or file.stat().st_size < 40:
                    issues = list(issues) + ["输出缺失"]
            except (RuntimeError, TimeoutError, OSError, subprocess.SubprocessError) as e:
                metrics, issues = {}, ["制作异常 " + type(e).__name__]
                if isinstance(e, TimeoutError):  # 同一 Comfy 任务可能仍在运行
                    self.record(key, tag, trial, file, metrics, issues)
                    raise Blocked(desc + "等待本机模型超时，确认队列后从此处继续。") from e
            self.record(key, tag, trial, file, metrics, issues)
            if not issues:
                self.log(
                    stage,
                    desc
                    + (
                        " · 待云端补审"
                        if metrics.get("warning") and key.startswith("video-")
                        else " · 通过"
                    ),
                )
                return file
            self.log("reject", desc + "未通过 · " + "、".join(issues)[:130])
        raise Blocked(
            desc
            + f"连续 {limit} 次未通过 · "
            + "、".join(issues)[:100]
            + "。可在此处继续，已通过片段保留。"
        )
