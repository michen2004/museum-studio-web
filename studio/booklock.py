"""标记预演所用的剧本、核验档及图版版本。只检查前后一致，不代替史审。"""

import hashlib
import json
import re

from .settings import Blocked, load


def fingerprint(plan):
    # 先经过存档格式的往返，确保数字键和元组在重读时一致。
    saved = json.loads(json.dumps(plan, allow_nan=False))
    canon = json.dumps(saved, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest()


def snapshot(plan, folder):
    links = {"plan": fingerprint(plan)}
    names = {"answer-audit.json", "dossier.json", "collection.jpg", "input.jpg"}
    if (folder / "dossier.json").is_file():
        pack = load(folder / "dossier.json")
        names.update(x.get("file", "") for x in (pack.get("gallery") or []))
    for name in sorted(names):
        if not name:
            continue
        path = folder / name
        if (
            not re.fullmatch(r"[-\w]+\.(?:jpe?g|png|json)", name, flags=re.IGNORECASE)
            or path.resolve().parent != folder.resolve()
        ):
            raise Blocked("审查记录的本地资料路径无效。")
        if path.is_file():
            with path.open("rb") as src:
                digest = hashlib.sha256()
                for part in iter(lambda: src.read(1 << 20), b""):
                    digest.update(part)
            links[name] = digest.hexdigest()
    return links


def check(book, plan, folder):
    if "reviewed" in book and book["reviewed"] != snapshot(plan, folder):
        raise Blocked(
            "分镜预演后剧本、动作、配音指示、史料或原图已变化，请重新核验和预演。"
        )
