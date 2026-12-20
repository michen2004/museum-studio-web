"""串行消费显存，任务之间不共享素材或路径。中断后显式继续，避免重启重复计费。"""

import base64
import io
import re
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PIL import Image, ImageOps

from .connect import DeepSeekFailure, ModelError
from .models import Brief
from .planner import compose, materials
from .settings import RUNS, Blocked, load, save

FILES = {
    "binding-review.json",
    "view-edit.json",
    "resumed.json", "language-edit.json",
    "model-usage.json",
    "camera-plan.json",
    "dialogue-review.json",
    "performance.json",
    "recommendation.json", "shotbook.json", "shotbook.md", "agenda.json",
    "storyboard.html", "storyboard.jpg", "answer-audit.json",
    "research.json",
    "identification.json",
    "script.pdf",
    "audition.wav",
    "reviews.json",
    "contact.jpg",
    "alignment.json",
    "image-search.json",
    "sound.json",
    "film.mp4",
    "poster.jpg",
    "subtitles.srt",
    "plan.json",
    "script.md",
    "shots.md",
    "sources.md",
    "direction.json",
    "dossier.json",
    "voices.json",
    "qc.json",
    "review-0.json",
    "review-1.json",
    "review-2.json",
    "review-3.json",
    "review-4.json",
}
executor = ThreadPoolExecutor(max_workers=1)
lock = threading.RLock()
busy = set()


def valid_id(k):
    return bool(re.fullmatch(r"(?:[a-f0-9]{32}|sample-[1-9])", k))


def folder_for(k):
    if not valid_id(k):
        raise FileNotFoundError()
    path = RUNS / k
    if not path.is_dir() or path.resolve().parent != RUNS:
        raise FileNotFoundError()
    return path


def optional(path):
    return load(path) if path.exists() else None


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def mark(folder, state, stage, msg, mode=None, can_switch=False):
    with lock:
        meta = optional(folder / "state.json") or dict(created=now(), events=[])
        meta["can_switch"] = can_switch
        if mode:
            meta["mode"] = mode
        meta["events"].append(dict(at=now(), stage=stage, message=msg))
        meta.update(stage=stage, state=state, message=msg, updated=now(), events=meta["events"][-300:])
        save(folder / "state.json", meta)


def decode_photo(payload):
    if len(payload) > 12 * 1024**2:
        raise ValueError("图片太大，最大 8 MB")
    data = base64.b64decode(payload, validate=True)
    if len(data) > 8 * 1024**2:
        raise ValueError("图片超过 8 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 18000000 or im.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError("不支持的照片格式或尺寸")
            pic = ImageOps.exif_transpose(im).convert("RGB")
            pic.thumbnail((2400, 2400))
            buf = io.BytesIO()
            pic.save(buf, format="JPEG", quality=95)
            return buf.getvalue()
    except Exception:
        raise ValueError("图片无效，限 JPEG、PNG、WebP，最大 1800 万像素") from None


def create(b, image=None):
    folder = RUNS / uuid.uuid4().hex
    folder.mkdir()
    if image:
        (folder / "input.jpg").write_bytes(decode_photo(image))
    if b.recognize and not image:
        raise ValueError("启用图片识别时请附图")
    save(folder / "request.json", b.model_dump())
    return folder


def require_book(folder):
    book=optional(folder/"shotbook.json") or {}
    checks=book.get("summary") or {}
    if checks.get("blocking")!=0 or not checks.get("shots"):
        raise Blocked("分镜尚未通过审查，请先查看分镜调度记录。")
    plan=load(folder/"plan.json")
    from .booklock import check as check_book
    check_book(book, plan, folder)
    from .binding import find as find_bindings
    issues = find_bindings(plan["shots"], optional(folder/"dossier.json") or {})
    if issues:
        raise Blocked(f"第{issues[0]['index']}镜" + issues[0]["reason"])
    rows=book.get("shots") or []
    if len(rows)!=len(plan["shots"]) or checks["shots"]!=len(rows):
        raise Blocked("分镜数量和制作计划不一致。")
    for r,s in zip(rows,plan["shots"]):
        if (any(r.get(k)!=s.get(k) for k in ("index","start","end","evidence","frame","action","camera"))
            or [(l["speaker"],l["text"]) for l in r["lines"]]!=[(l["speaker"],l["text"]) for l in s["lines"]]):
            raise Blocked("剧本与分镜审查记录不匹配，请重新规划。")
    if plan["direction"].get("required") and not book.get("answers"):
        raise Blocked("缺少可核对的分问记录。")


def execute(folder, action):
    from .usage import observe
    with observe(folder):
        return _execute(folder,action)


def _execute(folder,action):
    def log(stage, msg):
        mark(folder, "running", stage, msg)

    try:
        local_retry = action.startswith("qwen_")
        action = action.removeprefix("qwen_")
        mark(
            folder,
            "running",
            "start",
            "按选择改用本地 Qwen 重新核验和编剧" if local_retry else "读取任务设置",
            mode=action,
        )
        stored = load(folder / "request.json")
        # 历史任务可能带有已停用的开关。新 API 仍严格验证输入。
        stored.setdefault("suggest", False)
        stored.setdefault("auto_research", False)
        b = Brief(**{k: v for k, v in stored.items() if k in Brief.model_fields})
        worker = b.model_copy(update={"provider": "local", "cloud_identify": False}) if local_retry else b
        if action not in ("research","plan","produce","render"):
            raise Blocked("未知操作")
        if worker.draft_only and action not in ("plan","research"):
            raise Blocked("此任务仅限剧本与分镜，不执行视频生成。")
        if action=="render" and worker.personalize:
            require_book(folder)
        if worker.pitch and action != "render":
            from .personal import parse_pitch
            from .connect import Agents
            log("source","解析一句话中的文物、问题、片长与风格")
            worker=parse_pitch(worker, Agents(worker.provider,log))
            save(folder / "resolved.json",worker.model_dump())
            log("source", f"{worker.artifact} · {worker.duration} 秒 · {worker.style}")
        if action == "research":
            _, pack, _ = materials(worker, folder, log, research_only=True)
            mark(
                folder,
                "researched",
                "source",
                f"核验完成 · {len(pack['approved'])} 条通过。可在史料核验中查看。",
            )
            return load(folder / "state.json")
        if action != "render":
            a, p, d = materials(worker, folder, log)
            creative=worker.model_copy(update={"provider":b.provider}) if local_retry else worker
            plan=compose(creative, p, d, a, folder, log, voice_preview=action=="produce")
            if worker.personalize:
                from .shotbook import build
                log("review","按连续时间轴调度镜头，生成分镜图，核对物证、台词与关键动作")
                book=build(plan,p,folder)
                if book["summary"]["blocking"]:
                    raise Blocked("分镜检查发现未解决的问题，请查看分镜调度记录。")
                require_book(folder)
        if action == "plan":
            mark(folder, "planned", "review", "已完成剧本与分镜预演，未生成视频" if worker.draft_only else "已写好剧本和逐镜脚本，可预览或开始出片")
        else:
            from .render import render

            prepared = action=="produce" and bool(load(folder/"plan.json").get("review",{}).get("pace"))
            info = render(folder, log, prepared=True) if prepared else render(folder,log)
            mark(folder, "done", "qc", f"已交付 {int(info['seconds'])} 秒有声影片 · {info['shots']} 镜")
    except DeepSeekFailure as ex:
        mark(
            folder,
            "failed",
            "stop",
            str(ex)[:300],
            can_switch=not local_retry and action != "render" and not (folder / "plan.json").exists(),
        )
    except (Blocked, ModelError) as ex:
        mark(folder, "blocked" if isinstance(ex, Blocked) else "failed", "stop", str(ex)[:300])
    except Exception as ex:
        detail = traceback.extract_tb(ex.__traceback__)[-1]
        error = f"{type(ex).__name__} · {detail.name} 第 {detail.lineno} 行"
        mark(folder, "failed", "stop", error + "。请检查模型路径、依赖或本地服务后继续。")
    finally:
        with lock:
            busy.discard(folder.name)
    return load(folder / "state.json")


def schedule(folder, action):
    with lock:
        if folder.name.startswith("sample-"):
            raise ValueError("样片只读，使用同一设置新建即可")
        if folder.name in busy:
            raise ValueError("任务正在队列内")
        brief=load(folder/"request.json")
        if action in ("render","produce") and brief.get("draft_only"):
            raise ValueError("分镜预演任务不接受视频生成指令。")
        if action == "qwen":
            meta = load(folder / "state.json")
            prev = meta.get("mode")
            if (
                meta.get("state") != "failed"
                or not meta.get("can_switch")
                or prev not in ("plan", "research", "produce")
                or (folder / "plan.json").exists()
                or load(folder / "request.json").get("provider") not in ("auto", "deepseek")
            ):
                raise ValueError("仅在 DeepSeek 文字接口失败后，才能为本次任务选择本地 Qwen。")
            action = "qwen_" + prev
        elif action.startswith("qwen_"):
            raise ValueError("无效的任务操作")
        if action == "render" and not (folder / "plan.json").is_file():
            raise ValueError("尚未完成剧本复核")
        busy.add(folder.name)
        mark(folder, "queued", "queue", "已加入本地串行队列", mode=action)
        executor.submit(execute, folder, action)
    return folder.name


def summary(folder, detail=False):
    meta = optional(folder / "state.json")
    if not meta:
        return None
    if meta["state"] in ("running", "queued") and folder.name not in busy:
        meta.update(state="failed", message="服务曾中断，可从最后保存的剧本继续")
    plan = optional(folder / "plan.json")
    b = optional(folder / "resolved.json") or optional(folder / "request.json") or {}
    if not detail:
        meta.pop("events", None)
    meta.update(
        id=folder.name,
        title=plan["title"] if plan else (b.get("artifact") or b.get("question") or "新片")[:24],
        duration=b.get("duration"),
        style=plan["direction"]["style"] if plan else b.get("style"),
        question=b.get("question"),
        draft_only=bool(b.get("draft_only")),
        cinema=bool(b.get("cinema") or plan and plan.get("cinema")),
    )
    if detail:
        review = optional(folder / "reviews.json")
        if review:
            # 只有旧版影片需要展示曾经替换的机位。新影片锁定原始分镜。
            if plan and plan.get("cinema") and plan.get("version", 1) < 2:
                for shot in plan["shots"]:
                    key = f"video-{shot['index']:02}"
                    ix = review["accepted"].get(key)
                    if ix is None:
                        continue
                    actual = review["entries"][ix]["metrics"].get("retake")
                    if actual:
                        shot.update({k: actual[k] for k in ("camera", "frame", "beats", "action")})
            meta["audits"] = dict(
                total=review["total"],
                accepted=[
                    k
                    for k, i in review["accepted"].items()
                    if not review["entries"][i]["metrics"].get("cloud_pass") is False
                ],
                entries=[
                    dict(
                        key=r["key"],
                        trial=r["trial"],
                        accepted=r["accepted"],
                        selected=review["accepted"].get(r["key"]) == ix,
                        issues=r["issues"],
                        at=r["at"],
                        metrics={
                            k: v
                            for k, v in r["metrics"].items()
                            if k
                            in (
                                "score",
                                "voice",
                                "asr",
                                "speaker",
                                "text",
                                "method",
                                "cloud_pass",
                                "review_attempts",
                                "verified_frames",
                                "travel_px",
                                "trajectory",
                                "visible",
                                "duration",
                                "pitch_span",
                                "match",
                                "speaking_coverage",
                                "warning",
                                "with_audio",
                                "final_asr",
                                "final_match",
                                "mouth_variation",
                                "mouth_coverage",
                                "recheck",
                            )
                        },
                    )
                    for ix, r in enumerate(review["entries"])
                ],
            )
        meta.update(
            plan=plan,
            direction=optional(folder / "direction.json"),
            dossier=optional(folder / "dossier.json"),
            research=optional(folder / "research.json"),
            recommendation=optional(folder/"recommendation.json"),
            book=optional(folder/"shotbook.json"),
            answer_audit=optional(folder/"answer-audit.json"),
            usage=(optional(folder/"model-usage.json") or {}).get("summary"),
            qc=optional(folder / "qc.json"),
            files=sorted(f for f in FILES if (folder / f).exists()),
        )
    return meta
