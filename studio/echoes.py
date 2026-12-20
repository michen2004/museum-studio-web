"""跨幕对白里的重复解释。把可疑段落交给文学主编，向量本身不能证明史实或否决艺术呼应。"""

import itertools
import re
from collections import Counter
from difflib import SequenceMatcher

import numpy as np

from .encoder import encode


def analyse(rows, encoder=None):
    # 保留真实镜号，不能因为插入空镜而改变反馈指向。
    voiced = [r for r in rows if r.get("text")]
    lines = [r["text"] for r in voiced]
    normal = [re.sub(r"[^\u4e00-\u9fff\d]", "", w) for w in lines]
    semantics = None
    if lines:
        try:
            matrix = np.asarray((encoder or encode)(lines), dtype=np.float32)
            if (
                matrix.ndim == 2
                and matrix.shape[0] == len(lines)
                and np.isfinite(matrix).all()
            ):
                norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                if (norms > 1e-8).all():
                    matrix = matrix / norms
                    semantics = (matrix @ matrix.T).clip(0, 1)
        except (ValueError, RuntimeError, ImportError, OSError, MemoryError):
            pass
    pairs = []
    for i, j in itertools.combinations(range(len(voiced)), 2):
        a, b = voiced[i], voiced[j]
        common = sorted(set(a.get("ids", [])) & set(b.get("ids", [])))
        x, y = normal[i], normal[j]
        if min(len(x), len(y)) < 5:
            continue
        match = SequenceMatcher(None, x, y, autojunk=False)
        span = match.find_longest_match().size
        lexical = match.ratio()
        cosine = float(semantics[i, j]) if semantics is not None else None
        if (
            span >= 9
            or lexical >= 0.72
            or (common and cosine is not None and cosine >= 0.78)
            or (common and lexical >= 0.51 and (cosine is None or cosine >= 0.6))
        ):
            pairs.append(
                {
                    "shots": [a["index"], b["index"]],
                    "common": common,
                    "lexical": round(lexical, 3),
                    "semantic": round(cosine, 3) if cosine is not None else None,
                    "roles": [a.get("speaker", ""), b.get("speaker", "")],
                }
            )
    repeated = Counter(k for p in pairs for k in p["shots"])
    cited = Counter(k for r in voiced for k in set(r.get("ids", [])))
    heavy = [
        {"fact": k, "shots": [r["index"] for r in voiced if k in r.get("ids", [])]}
        for k, n in cited.most_common()
        if n >= 4
    ]
    return {
        "mode": "bge-m3" if semantics is not None else "lexical",
        "pairs": pairs,
        "concentration": heavy,
        "clusters": [k for k, n in sorted(repeated.items()) if n >= 2],
        "spoken": len(lines),
    }


def for_shots(shots, encoder=None):
    return analyse(
        [
            {
                "index": i,
                "speaker": l["speaker"],
                "text": l["text"],
                "ids": s["evidence"],
            }
            for i, s in enumerate(shots, 1)
            for l in s["lines"]
        ],
        encoder,
    )


def for_draft(acts):
    flat = [x for act in acts for x in act]
    return analyse(
        [
            {"index": i, "speaker": r["who"], "text": r["say"], "ids": r["ids"]}
            for i, r in enumerate(flat, 1)
        ]
    )
