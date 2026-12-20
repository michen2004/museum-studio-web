"""只使用当前工作空间的 .env 与服务进程环境变量。"""

from pathlib import Path
import json, os, uuid
import time

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".runtime"


def config():
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text("utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


config()
RUNS = Path(os.getenv("MUSEUM_RUNS", ROOT / "runs")).resolve()
RUNS.mkdir(parents=True, exist_ok=True)
MODELS = Path(os.getenv("MUSEUM_MODEL_DIR", ROOT / "models")).resolve()
COMFY_ROOT = Path(os.getenv("COMFY_ROOT", WORK / "ComfyUI")).resolve()
COMFY_MODELS = Path(os.getenv("COMFY_MODELS", COMFY_ROOT / "models")).resolve()
COMFY_URL = os.getenv("COMFY_URL", "http://127.0.0.1:8197").rstrip("/")
DS_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")


def secret(name):
    return os.getenv(name, "").strip()


def load(path):
    # Windows 在原子替换目标的瞬间也可能拒绝读操作。只重读文件，不重启任务。
    for delay in (0.02, 0.05, 0.12, 0.25, None):
        try:
            return json.loads(Path(path).read_text("utf-8-sig"))
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def save(path, obj):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.parent / (uuid.uuid4().hex[:14] + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    # Windows 读者短暂持有目标文件时只重试原子替换，不重复调用上游付费服务。
    try:
        for delay in (0.04, 0.08, 0.16, 0.32, 0.64, 1.0, None):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if delay is None:
                    raise
                time.sleep(delay)
    finally:
        tmp.unlink(missing_ok=True)


def local(url):
    from urllib.parse import urlparse

    p = urlparse(url)
    if p.scheme != "http" or p.hostname not in ("127.0.0.1", "localhost", "::1") or p.username or p.password:
        raise ValueError("仅可连接本机 HTTP 服务")
    return url


class Blocked(ValueError):
    """缺少可支持结论的材料，禁止进入渲染。"""
