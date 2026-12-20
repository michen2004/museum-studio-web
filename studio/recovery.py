"""显式复用时，严格核对相同请求的文字定稿。新任务仍须重做配音、取景和审核。"""

import re
from .settings import load, save
from .prose import pacing, quote_repeats


def same_request(current, prior):
    return current.get("reuse") is True and current == {**prior, "reuse": True}


def verify_stage(task, final, report, claims):
    lines = final["lines"]
    if (
        not lines
        or final["edits"]
        or report["issues"]
        or len(lines) != len(task["镜号"])
        or len(report["relations"]) != len(lines)
        or task["本段依据"] != {k: claims[k] for k in task["本段依据"]}
        or pacing(lines, task)
        or quote_repeats(lines, claims.values(), task["对象"])
    ):
        return False
    needed = {"人物指代", "叙事连贯", "文学表现"} | {"回答" + k for k in task["要点"]}
    for row in final["checks"]:
        if (
            row["status"] != "通过"
            or not 1 <= row["index"] <= len(lines)
            or row["quote"] != lines[row["index"] - 1]
        ):
            return False
        needed.discard(row["item"])
    pairs = [r for r in final["checks"] if r["item"] == "相邻语义"]
    if needed or len(pairs) != len(lines) - 1:
        return False
    for i, r in enumerate(pairs):
        if r["pair"] != [i + 1, i + 2] or [r["before"], r["after"]] != lines[i : i + 2]:
            return False
    for i, (line, r) in enumerate(zip(lines, report["relations"]), 1):
        if (
            r["index"] != i
            or r["status"] not in ("通过", "无断言")
            or r["line"] != line
            or r.get("caption")
            or r.get("replacement")
            or r.get("warnings")
        ):
            return False
        if r["status"] == "通过" and (
            not r["anchor"] or claims.get(r["evidence"]) != r["anchor"]
        ):
            return False
    return True


def recover(folder, pack, task, log):
    if not (folder / "request.json").exists() or any(folder.glob("writing-attempt-*")):
        return
    request = load(folder / "request.json")
    if (
        not request.get("reuse")
        or request.get("sources")
        or request.get("pages")
        or (folder / "input.jpg").exists()
    ):
        return
    for prev in sorted(
        folder.parent.glob("*/request.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ):
        old = prev.parent
        if (
            old == folder
            or not re.fullmatch("[0-9a-f]{32}", old.name)
            or old.is_symlink()
        ):
            continue
        try:
            if not same_request(request, load(prev)) or (old / "input.jpg").exists():
                continue
            state = load(old / "state.json")
            remaster = (
                state["state"] == "done" and request.get("strict_gallery") is True
            )
            if not remaster and (
                state["state"] != "blocked"
                or not state["message"].startswith(("干声边界实测留白", "实测旁白"))
            ):
                continue
            dossier = load(old / "dossier.json")
            previous = load(old / "writing-input.json")
            if (
                pack["case"] != dossier["case"]
                or previous["提问"] != task["提问"]
                or task["对象"] != previous["对象"]
                or (not remaster and previous["本段依据"] != task["本段依据"])
                or pack["knowledge"]["admission"] != dossier["knowledge"]["admission"]
                or not pack.get("official_photo")
                or pack["official_photo"] != dossier.get("official_photo")
            ):
                continue
            counts = [int(f.stem.split("-")[1]) for f in old.glob("review-*.json")]
            last = max(counts)
            report = load(old / f"review-{last}.json")
            final = load(old / f"editing-{last}.json")[-1]
            if not verify_stage(previous, final, report, task["本段依据"]):
                continue
            if remaster:
                plan = load(old / "plan.json")
                if (
                    plan["mode"] != "馆藏档案纪实"
                    or plan["duration"] != request["duration"]
                    or final["lines"] != [s["lines"][0]["text"] for s in plan["shots"]]
                    or final["lines"]
                    != [v["text"] for v in load(old / "voices.json")["performance"]]
                    or len(load(old / "qc.json")["alignment"]) != len(final["lines"])
                    or not (old / "film.mp4").is_file()
                    or not all(s["ok"] for s in plan["review"]["alignment"])
                ):
                    continue
                if not {x["kind"] for x in dossier["gallery"]} <= {
                    x["kind"] for x in pack["gallery"]
                }:
                    continue
            records = {
                f.name: load(f)
                for f in old.glob("*.json")
                if re.fullmatch(
                    r"(?:writing-input|first-script|literary-script|woven|grounded-script|editing-\d+|review-\d+)\.json",
                    f.name,
                )
            }
            if not records.get("first-script.json"):
                continue
            if remaster:
                records["writing-input.json"]["已核图版"] = task["已核图版"]
        except (OSError, KeyError, ValueError, TypeError, IndexError):
            continue
        for name, value in records.items():
            save(folder / name, value)
        proof = dict(
            source=old.name,
            stage="已核准终稿",
            rounds=last + 1,
            method=(
                "同请求已审文字重制 · 新配音、新取景与独立审图"
                if remaster
                else "同请求配音重试 · 已逐字核对原审稿、原图及证据版本"
            ),
            issues=[],
            relations=[
                records[f"review-{n}.json"]["relations"] for n in range(last + 1)
            ],
        )
        save(folder / "voice-recovery.json", proof)
        log(
            "review",
            f"已确认同一请求、图像、核准事实、逐对检查与史审终稿 · 自动接续 {old.name[:8]} 重新配音",
        )
        return final["lines"]
