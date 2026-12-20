"""当前库完全匹配时，从失败档案片中找最后一份通过独立史审的文字初稿。每次重新复审。"""

from __future__ import annotations

import re
from hashlib import sha256

from .knowledge import KB, records
from .models import Brief
from .recovery import verify_stage
from .settings import Blocked, load, save


def snapshot_matches(pack):
    if pack["case"] not in KB["cases"]:
        return False
    obj = KB["cases"][pack["case"]]
    facts = {r["id"]: r for r in records(pack["case"])}
    return bool(
        pack["approved"]
        and obj.get("admission")
        and obj["admission"] == pack.get("knowledge", {}).get("admission")
        and pack["title"] == obj["title"]
        and pack["limits"] == obj["limits"]
        and pack["knowledge"]["version"] == KB["version"]
        and len({r["id"] for r in pack["approved"]}) == len(pack["approved"])
        and all(
            r["id"] in facts and all(r.get(k) == v for k, v in facts[r["id"]].items())
            for r in pack["approved"]
        )
    )


def previous(source, *, repair_view=False):
    from .jobs import folder_for

    old = folder_for(source)
    if (
        old.is_symlink()
        or old.resolve().parent != old.parent.resolve()
        or load(old / "state.json")["state"]
        not in ({"planned"} if repair_view else {"blocked", "failed"})
    ):
        raise Blocked("仅支持当前项目里已经停止的未通过任务")
    pack = load(old / "dossier.json")
    worker = Brief.model_validate(load(old / "resolved.json"))
    d = load(old / "direction.json")
    if not (
        worker.personalize
        and worker.draft_only
        and not worker.cinema
        and not worker.reuse
        and not worker.sources
        and not worker.pages
        and not worker.recognize
        and worker.provider == "deepseek"
        and not (old / "input.jpg").exists()
        and d["style"] == "档案纪实"
        and d.get("required")
        and snapshot_matches(pack)
    ):
        raise Blocked(
            "仅可接续同一资料库、同一身份和同一史料的档案分镜任务。请重新核验。"
        )
    images = {}
    for asset in pack.get("gallery", []):
        path = old / asset["file"]
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-]+\.jpe?g", asset["file"])
            or path.resolve().parent != old.resolve()
        ):
            raise Blocked("原图版路径无效")
        data = path.read_bytes()
        if sha256(data).hexdigest() != asset["sha256"]:
            raise Blocked("原图版内容已发生变化")
        images[path.name] = data
    if pack.get("official_photo") and "collection.jpg" not in images:
        raise Blocked("原图版没有完整核对记录")
    claims = {r["id"]: r["claim"] for r in pack["approved"]}
    core = {k for q in d["required"] for k in q["ids"]}
    if repair_view:
        from .jobs import require_book
        from .view_promises import check as check_views

        require_book(old)
        original = load(old / "plan.json")
        if (
            original["mode"] != "馆藏档案纪实"
            or original["direction"] != d
            or not load(old / "request.json").get("draft_only")
            or any(
                len(s["lines"]) != 1 or s["lines"][0]["speaker"] != "旁白"
                for s in original["shots"]
            )
        ):
            raise Blocked("只允许对同一问题的静态馆藏图版复审。")
        spoken = [s["lines"][0]["text"] for s in original["shots"]]
        if not check_views(spoken, pack.get("gallery")):
            raise Blocked("该任务未检出无法兑现的取景要求。")
    for arc in [old] + (
        [] if repair_view else sorted(old.glob("writing-attempt-*"), reverse=True)
    ):
        if arc.is_symlink() or not (arc / "writing-input.json").is_file():
            continue
        candidates = sorted(arc.glob("editing-[0-9].json"))
        reviews = sorted(arc.glob("review-[0-9].json"))
        if not candidates or not reviews:
            continue
        task = load(arc / "writing-input.json")
        final = load(candidates[-1])[-1]
        if repair_view and (
            final["lines"] != spoken
            or task.get("已核图版")
            != [{k: g[k] for k in ("id", "kind", "view")} for g in pack["gallery"]]
        ):
            raise Blocked("审校底稿或视角已经变更，请先重新核验。")
        if (
            task["对象"] != pack["title"]
            or task["提问"] != d["intent"]
            or task["片长秒"] != worker.duration
            or not task.get("故事分镜优化")
            or set(task.get("本题核心编号", [])) != core
            or not set(task["本段依据"]) <= set(pack["scope"]["ids"])
            or not verify_stage(task, final, load(reviews[-1]), claims)
        ):
            continue
        return old, worker, pack, d, task, final["lines"], images, arc
    raise Blocked("没有可重审的、与当前问题及完整核验记录匹配的文字稿。")


def rework(lines, task, pack, d, agent, folder):
    from .archival import storyboard
    from .diction import polish
    from .narrative import refine, valid_line

    save(folder / "writing-input.json", task)
    save(folder / "first-script.json", lines)
    from .view_promises import remove_standalone_cues

    revised, changes = remove_standalone_cues(lines, task.get("已核图版"))
    if changes:
        save(folder / "view-edit.json", changes)
        fresh = revised
        agent.log(
            "review", "移除没有图版支持的单独转面提示，重新核对全稿的史实、节奏和图版"
        )
    elif (folder / "review-locator.json").is_file():
        fresh = lines.copy()
        agent.log(
            "review",
            "保留已通过史审的原话，重新审核全文和分问引文，不因定位缺失重写旁白",
        )
    else:
        fresh = polish(agent, lines, task, valid_line, folder)
    lines, _ = refine(
        agent,
        fresh.copy(),
        task["本段依据"],
        task=task,
        limit=5,
        record=lambda rows: save(folder / "editing-0.json", rows),
    )
    return storyboard(lines, task["本段依据"], pack, d, agent, folder)


def submit(source, *, repair_view=False):
    from .jobs import create, mark, require_book
    from .connect import Agents
    from .planner import compose, sources_doc
    from .shotbook import build
    from .usage import observe

    old, b, p, d, task, lines, images, arc = previous(source, repair_view=repair_view)
    folder = create(b)

    def log(stage, text):
        mark(folder, "running", stage, text, mode="plan")
        print(folder.name, text, flush=True)

    try:
        with observe(folder):
            log(
                "review",
                "从原图版预演另开取景复审副本"
                if repair_view
                else "从同一问题的未通过任务恢复初稿，重新做完整文字和画面核验",
            )
            save(
                folder / "resumed.json",
                dict(
                    source=source,
                    repair_view=repair_view,
                    attempt=arc.name,
                    version=KB["version"],
                    fresh_review=True,
                ),
            )
            save(folder / "resolved.json", b.model_dump())
            for name in (
                "recommendation.json",
                "agenda.json",
                "image-search.json",
                "dossier.json",
                "direction.json",
            ):
                if (old / name).is_file():
                    save(folder / name, load(old / name))
            for name, data in images.items():
                (folder / name).write_bytes(data)
            sources_doc(p, folder)
            if arc == old and not repair_view and (old / "answer-audit.json").is_file():
                from .reading_notes import transcript_key

                failed = load(old / "answer-audit.json")
                draft = (
                    load(old / "draft.json") if (old / "draft.json").is_file() else []
                )
                if (
                    failed.get("passed") is False
                    and failed.get("issues")
                    and draft
                    and all("答案镜缺少匹配的直接依据" in x for x in failed["issues"])
                    and failed.get("question") == d["intent"]
                    and failed.get("transcript") == transcript_key(draft)
                    and all(len(s["lines"]) == 1 for s in draft)
                    and [s["lines"][0]["text"] for s in draft] == lines
                ):
                    save(
                        folder / "review-locator.json",
                        {"source": source, "transcript": failed["transcript"]},
                    )
            a = Agents("deepseek", log)
            plan = compose(b, p, d, a, folder, log, working_copy=(lines, task))
            build(plan, p, folder)
            require_book(folder)
            mark(
                folder,
                "planned",
                "review",
                "重审完成，已核对口播与静态分镜。未制作音视频。",
            )
    except Exception as exc:
        reason = str(exc)[:160] if isinstance(exc, Blocked) else type(exc).__name__
        mark(folder, "blocked", "stop", "重审未完成 · " + reason)
        raise
    return folder
