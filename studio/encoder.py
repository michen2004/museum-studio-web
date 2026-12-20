"""BGE-M3 本地编码。仅加载用户提供的 ONNX 目录，不访问模型仓库。"""

import os
from collections import OrderedDict
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

import numpy as np

from .settings import MODELS, load

_DIM = 1024
_BATCH = 8
_TOKENS = 512  # 画像、短问题及核准摘要。限制自注意力内存，避免长文本占满工作台。
_CACHE = 512
_FILES = ("config.json", "tokenizer.json", "model.onnx", "model.onnx_data")
_lock = Lock()
_runtime = None
_failure = None


class EncoderError(RuntimeError):
    """模型、分词或推理故障。对外错误不含文件路径、原始文本或底层异常。"""


def _location():
    custom = os.getenv("MUSEUM_BGE_DIR", "").strip()
    if custom:
        return Path(custom)
    return MODELS / "bge-m3" / "onnx"


def _identify():
    # 健康检查只看本地配置、依赖和文件状态，不在每次轮询时读入 2GB 权重。
    try:
        path = _location()
        stats = [
            (s.st_size, s.st_mtime_ns)
            for s in ((path / name).stat() for name in _FILES)
        ]
        if not all(size > 0 for size, _ in stats):
            raise EncoderError("BGE-M3 模型目录中有空文件")
        config = load(path / "config.json")
        if (
            config.get("hidden_size") != _DIM
            or config.get("model_type") != "xlm-roberta"
        ):
            raise EncoderError("需要 1024 维 BGE-M3 编码器")
    except FileNotFoundError:
        raise EncoderError("BGE-M3 文件不完整，请检查 MUSEUM_BGE_DIR") from None
    except (OSError, AttributeError, ValueError):
        raise EncoderError("无法读取 BGE-M3 配置或模型文件") from None
    if not find_spec("onnxruntime") or not find_spec("tokenizers"):
        raise EncoderError("请安装项目依赖 onnxruntime 与 tokenizers")
    # 本地缓存版本，文件更新后切换。不同主机的时间戳可能不同。
    stamp = sha256(repr((stats, _TOKENS)).encode()).hexdigest()[:16]
    return path, "bge-m3-onnx-" + stamp


def encoder_status() -> dict:
    """available 表示文件和依赖就绪。loaded 表示当前版本已完成实际推理。"""
    try:
        key = _identify()
    except EncoderError as exc:
        return {
            "available": False,
            "loaded": False,
            "dimensions": _DIM,
            "version": "",
            "reason": str(exc),
        }
    failure = _failure
    reason = failure[1] if failure and failure[0] == key else ""
    runtime = _runtime
    loaded = bool(runtime and runtime.key == key and runtime.cache)
    return {
        "available": not reason,
        "loaded": loaded,
        "indexed_texts": len(runtime.static) if loaded else 0,
        "dimensions": _DIM,
        "version": key[1],
        "reason": reason,
    }


class _Runtime:
    def __init__(self, key):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.key = key
        self.cache = OrderedDict()
        from .topic_index import approved_only
        self.static = approved_only(key[1])
        path = key[0]
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        if self.tokenizer.token_to_id("<pad>") != 1:
            raise EncoderError("BGE-M3 分词器不匹配")
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=_TOKENS)
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        self.session = ort.InferenceSession(
            str(path / "model.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        if "sentence_embedding" not in {out.name for out in self.session.get_outputs()}:
            raise EncoderError("BGE-M3 缺少句向量输出 sentence_embedding")

    def batch(self, texts):
        encoded = self.tokenizer.encode_batch(texts)
        inputs = {
            "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": np.asarray(
                [item.attention_mask for item in encoded], dtype=np.int64
            ),
        }
        # 该图另有三维 token_embeddings；句向量已在图中取首位，不能再做均值池化。
        raw = self.session.run(["sentence_embedding"], inputs)[0]
        vectors = np.asarray(raw, dtype=np.float32)
        if vectors.shape != (len(texts), _DIM):
            raise EncoderError("BGE-M3 句向量维度异常")
        norm = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(norm).all() or (norm < 1e-8).any():
            raise EncoderError("BGE-M3 返回无效句向量")
        return vectors / norm

    def run(self, texts):
        # 仅只读索引可跨进程复用。观众问题和画像产生的新向量永不写入题库。
        keys = [sha256(text.encode()).digest() for text in texts]
        unique = dict(zip(keys, texts))
        rows = {k: self.cache[k] for k in unique if k in self.cache}
        rows.update((k, self.static[k]) for k in unique if k not in rows and k in self.static)
        todo = sorted(
            (k for k in unique if k not in rows), key=lambda k: len(unique[k])
        )
        for offset in range(0, len(todo), _BATCH):
            part = todo[offset : offset + _BATCH]
            vectors = self.batch([unique[k] for k in part])
            rows.update(zip(part, vectors, strict=True))
        for k in unique:
            self.cache[k] = rows[k]
            self.cache.move_to_end(k)
            if len(self.cache) > _CACHE:
                self.cache.popitem(last=False)
        return np.stack([rows[k] for k in keys])


def encode(texts: list[str]) -> np.ndarray:
    """返回逐行 L2 归一化的 float32 矩阵。任何一批失败时不交付部分结果。"""
    global _runtime, _failure
    if not isinstance(texts, list) or any(
        not isinstance(t, str) or not t.strip() for t in texts
    ):
        raise ValueError("BGE-M3 需要非空字符串组成的列表")
    if not texts:
        return np.empty((0, _DIM), dtype=np.float32)
    # 共享一个 CPU 会话，防止多个请求同时加载权重或并发推理耗尽内存。
    with _lock:
        key = _identify()
        try:
            if _runtime is None or _runtime.key != key:
                _runtime = None
                _runtime = _Runtime(key)
            data = _runtime.run(texts)
        except EncoderError as exc:
            _failure = (key, str(exc))
            raise
        except Exception:  # noqa: BLE001 — tokenizers 与 ONNX Runtime 的异常类型不同，原文可能含私人路径。
            message = "BGE-M3 本地推理失败" if _runtime else "BGE-M3 本地模型加载失败"
            _failure = (key, message)
            raise EncoderError(message) from None
        _failure = None
        return data
