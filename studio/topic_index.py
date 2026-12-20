"""预编码的已核准题库。程序运行时仅可读取，缺失或失配时仍可实时推理。"""

import os
from hashlib import sha256
from uuid import uuid4

import numpy as np

from .settings import ROOT

INDEX = ROOT / "data" / "topic-vectors.bin"
MAGIC = b"MUSEUM-BGE-01"
DTYPE = np.dtype([("key", "V32"), ("features", "<f4", (1024,))])
MAX_ROWS = 4096


def build(path, version, texts, matrix):
    rows = np.empty(len(texts), dtype=DTYPE)
    if (
        matrix.shape != (len(texts), 1024)
        or len(set(texts)) != len(texts)
        or not 0 < len(texts) <= MAX_ROWS
    ):
        raise ValueError("题库向量长度、数量或唯一性异常。")
    rows["key"] = [sha256(t.encode("utf-8")).digest() for t in texts]
    rows["features"] = matrix
    payload = rows.tobytes()
    header = MAGIC + sha256(version.encode()).digest() + sha256(payload).digest()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid4().hex}.partial")
    try:
        tmp.write_bytes(header + payload)
        if len(read(tmp, version)) != len(texts):
            raise ValueError("题库向量校验失败，不更新缓存。")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path, version):
    head = MAGIC + sha256(version.encode()).digest()
    try:
        with path.open("rb") as stream:
            if stream.read(len(head)) != head:
                return {}
            expected = stream.read(32)
            data = stream.read(MAX_ROWS * DTYPE.itemsize + 1)
    except OSError:
        return {}
    if not data or len(data) % DTYPE.itemsize or sha256(data).digest() != expected:
        return {}
    rows = np.frombuffer(data, dtype=DTYPE)
    matrix = rows["features"]
    if not np.isfinite(matrix).all() or not np.allclose(
        np.linalg.norm(matrix, axis=1), 1, rtol=1e-5
    ):
        return {}
    index = {bytes(r["key"]): r["features"] for r in rows}
    return index if len(index) == len(rows) else {}


def approved_only(version):
    if os.environ.get("MUSEUM_TOPIC_CACHE") == "0":
        return {}
    return read(INDEX, version)


def prepare():
    """仅从核准题库本地重建索引，不读取用户画像、任务或提问。"""
    from .connect import Agents
    from .encoder import encode, encoder_status
    from .evidence import retrieve, verify
    from .knowledge import KB
    from .models import Brief
    from .recommend import candidate_text, pool

    status = encoder_status()
    if not status["available"]:
        raise SystemExit(status["reason"])
    agent = Agents("library", lambda *_: None)
    texts = []
    for key, item in KB["cases"].items():
        brief = Brief(artifact=item["title"], provider="library")
        pack = verify(retrieve(brief, agent=agent), agent)
        if pack["case"] != key:
            continue
        facts, topics = pool(pack)
        for topic in topics:
            texts.append(candidate_text(topic, [facts[i] for i in topic["evidence"]]))
            texts.append(topic["question"])
    texts = list(dict.fromkeys(texts))
    if not texts:
        raise SystemExit("没有通过审核的题面。")
    vectors = encode(texts)
    if status["version"] != encoder_status()["version"]:
        raise SystemExit("编码器在运行时发生变化，请重新执行。")
    build(INDEX, status["version"], texts, vectors)
    print(f"已在本地编入 {len(texts)} 条题面与依据。重启服务后生效。")


if __name__ == "__main__":
    prepare()
