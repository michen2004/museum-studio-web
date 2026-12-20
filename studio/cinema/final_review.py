"""按文件摘要复核。云端中断不计拍摄次数，真实退回才消耗拍摄额度。"""

import time
import cv2 as cv

from .vision import shoot, semantic, movie_review, anchor_key
from ..settings import save, Blocked, secret
from .control import digest
from .tally import lock


class Remaining:
    """补审判退时只用本轮剩余的拍摄次数。"""

    def __init__(self, ledger, remaining):
        self.ledger = ledger
        self.remaining = remaining

    def __getattr__(self, name):
        return getattr(self.ledger, name)

    def choose(self, key, inputs, ext, limit, make, stage, desc):
        def next_take(file, seed, ix, issues):
            return make(file, seed, ix + max(0, limit - self.remaining), issues)

        return self.ledger.choose(key, inputs, ext, min(limit, self.remaining), next_take, stage, desc)


def pending(row, s):
    m = row["metrics"]
    return (
        m.get("warning")
        or m.get("cloud_pass") is not True
        or m.get("review_sha256") != row.get("sha256")
        or m.get("review_lock") != lock(s)
    )


def deferred(ledger, plan, *, review_only=False):
    if plan.get("provider") not in ("auto", "deepseek"):
        return
    if not secret("DEEPSEEK_API_KEY"):
        raise Blocked("无法补审，缺少云端配置。")
    from ..comfy import Comfy

    api = None
    held = {}
    shots = plan["shots"][:-1]
    if review_only:
        shots = [s for s in shots if ledger.item(f"video-{s['index']:02}") is not None]
    for round_no, delay in enumerate((0, 3, 7, 15, 24, 40), 1):
        targets = []
        for s in shots:
            key = f"video-{s['index']:02}"
            row = ledger.item(key)
            if row is None:
                held[key] = "缺少已验收镜头"
            elif pending(row, s):
                targets.append((s, key, row))
        if not targets:
            break
        if delay:
            time.sleep(delay)
        for s, key, row in targets:
            i = s["index"]
            ledger.log("review", f"第 {i} 镜 · 云端补审第 {round_no} 轮")
            if digest(ledger.file(row)) != row.get("sha256"):
                raise Blocked(f"第 {i} 镜文件已改变")
            m = row["metrics"]
            ref = ledger.path(anchor_key(plan, s))
            _, bad, frames = movie_review(ledger.file(row), s["frames"])
            if not bad:
                try:
                    out, bad = semantic(plan, s, frames, cv.imread(str(ref)), [True] if s["actor"] else [])
                except Blocked:
                    out = {"warning": "云端补审暂不可用", "cloud_pass": False}
                if m.get("warning"):
                    m.setdefault("initial_warning", m.pop("warning"))
                m.update(out, recheck=True, review_attempts=m.get("review_attempts", 1) + 1)
                if out.get("warning"):
                    m["cloud_pass"] = False
                    save(ledger.journal, ledger.data)
                    ledger.log("warning", f"第 {i} 镜待补审，继续检查其余镜头")
                    continue
                m.update(cloud_pass=not bad, review_sha256=row["sha256"], review_lock=lock(s))
            if not bad:
                save(ledger.journal, ledger.data)
                ledger.log("review", f"第 {i} 镜 · 补审通过")
                continue
            row.update(accepted=False, issues=bad + ([m["fix"]] if m.get("fix") else []))
            ledger.data["accepted"].pop(key, None)
            save(ledger.journal, ledger.data)
            ledger.log("reject", f"第 {i} 镜补审退回 · " + "、".join(bad)[:100])
            if review_only:
                held[key] = "任务已中止，不再重拍"
                continue
            budget = 5 if plan.get("artifact_ref") and not s.get("plate") else 3
            available = budget - (1 + (row["trial"] - 1) % budget)
            if not available:
                held[key] = "本轮重拍次数已用完"
                continue
            if api is None:
                api = Comfy(ledger.log)
            try:
                shoot(Remaining(ledger, available), api, plan, s, ref)
            except Blocked as exc:
                held[key] = str(exc)
    missing = []
    for s in shots:
        k = f"video-{s['index']:02}"
        row = ledger.item(k)
        if not row or pending(row, s):
            missing.append(str(s["index"]))
    if missing:
        raise Blocked(
            "第 "
            + "、".join(missing)
            + " 镜尚无有效云端通过报告，保留进度并禁止发布。"
            + next(iter(held.values()), "")
        )
