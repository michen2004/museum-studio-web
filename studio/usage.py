"""按任务记录文字接口回包。只记数量、角色、延时，不保留用户文本、密钥或推理内容。"""

import re
import time
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

from .settings import load, save

_sink = ContextVar("studio_text_usage", default=None)


@contextmanager
def observe(folder):
    slot = _sink.set(folder / "model-usage.json")
    try:
        yield
    finally:
        _sink.reset(slot)


def report_response(system, model, reasoning, started, status, data):
    path = _sink.get()
    if path is None:
        return
    try:
        found = re.match(r"你是博物馆影片制作组的([\u4e00-\u9fff]{1,24})。", system)
        usage = data.get("usage", {}) if isinstance(data, dict) else {}

        def count(key):
            v = usage.get(key) if isinstance(usage, dict) else None
            return v if type(v) is int and v >= 0 else None

        reply = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "role": found[1] if found else "文本服务",
            "model": model,
            "thinking": bool(reasoning),
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "status": status,
            "input": count("prompt_tokens"),
            "output": count("completion_tokens"),
            "total": count("total_tokens"),
        }
        items = load(path)["responses"] if path.is_file() else []
        items.append(reply)
        totals = {
            "responses": len(items),
            "metered": sum(x["total"] is not None for x in items),
            "tokens": sum(x["total"] or 0 for x in items),
            "elapsed_ms": sum(x["elapsed_ms"] for x in items),
            "roles": dict(Counter(x["role"] for x in items)),
        }
        save(path, {"summary": totals, "responses": items})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # 统计文件异常不能触发再次计费或跳过场景审核。
        return
