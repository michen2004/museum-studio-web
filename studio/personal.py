"""一句话与常规表单共用已审核的制作管线。历史线索为显式可关闭的项目创作偏好。"""

from copy import deepcopy
import os
from pathlib import Path

from .connect import Agents
from .approach import orient
from .evidence import infer, retrieve, verify
from .knowledge import ANGLES, subjects
from .models import Brief, Profile
from .recommend import recommend
from .settings import ROOT, Blocked, load, save

PROJECT = load(ROOT / "data/project_preferences.json")


def _style(b, pack, d, angle):
    if b.style != "自动":
        return b.style
    if b.question or d.get("child"):
        return d["style"]
    if pack.get("knowledge", {}).get("admission"):
        return "档案纪实"
    if angle == "工艺技术":
        return "结构图解"
    if angle == "艺术表现":
        return "艺术赏析"
    return "电影叙事" if pack["case"] in ("letters", "ford") else "档案纪实"


def _order(topic, signal):
    return sorted(
        topic["angles"],
        key=lambda x: (-topic["angles"][x], -signal["affinity"].get(x, 0)),
    )


def _topic_direction(b, d, topic, signals):
    """固定题目、自动首选和备选共用的视角顺序。不让预览改动原始导演方案。"""
    out = dict(
        d, intent=topic["question"], selected_topic=topic, prefs=signals["affinity"]
    )
    if b.angle == "自动":
        ordered = _order(topic, signals)
        if ordered and ordered[0] in ANGLES:
            out["angle"] = ordered[0]
            out["secondary"] = next(
                k
                for k in ordered + signals["angles"] + [d.get("secondary")] + ANGLES
                if k in ANGLES and k != out["angle"]
            )
    return out


def treatment_hint(b, pack, d, report):
    topics = report["topics"]
    signals = report["signals"]

    def view(topic=None):
        if topic is not None and not b.question:
            trial = _topic_direction(b, d, topic, signals)
        else:
            trial = dict(
                d, intent=b.question or d.get("intent", ""), prefs=signals["affinity"]
            )
        trial["style"] = _style(b, pack, trial, trial["angle"])
        orient(trial)
        return {k: trial[k] for k in ("angle", "style", "lens", "analogy")}

    options = {t["topic_id"]: view(t) for t in topics} if not b.question else {}
    main = options[topics[0]["topic_id"]] if options else view()
    claims = {x["id"]: x["claim"] for x in pack["approved"]}
    explainer = []
    if b.question:
        explainer.append("以原问为准，题库相似项仅用于寻找线索")
    if signals["angles"]:
        explainer.append("关注" + "、".join(signals["angles"][:2]))
    if signals["excluded"]:
        explainer.append("备选排除" + "、".join(signals["excluded"]))
    if report.get("held_topics"):
        explainer.append(f"暂缓 {len(report['held_topics'])} 道部位或操作依据不足的候选题")
    coverage = report.get("coverage", {})
    if coverage.get("applied"):
        explainer.append(coverage["reason"])
    if report.get("feedback_order", {}).get("applied"):
        explainer.append(report["feedback_order"]["reason"])
    feedback = report.get("feedback") or {}
    if feedback.get("count"):
        if feedback["used"]:
            explainer.append(
                f"按本机{feedback['count']}条反馈调整延伸题"
                if b.question
                else f"已参考本机{feedback['count']}条反馈"
            )
        else:
            explainer.append("本机反馈未拉开本次题目的差异")
    if not signals["angles"] and not b.question:
        explainer.append("兴趣未明，保留策展顺序或匹配已选深度")
    return {
        **main,
        "directions": options,
        "depth": d["depth"],
        "hints": explainer,
        "topic_styles": {
            t["topic_id"]: options.get(t["topic_id"], main)["style"] for t in topics
        },
        "references": {
            i: claims[i]
            for t in (report.get("matches", [])[:1] + topics)
            for i in t["evidence"]
        },
    }


def parse_pitch(b, agent=None):
    from .oneliner import for_other_viewer, parse

    if not b.pitch:
        return b
    data = parse(b.pitch, agent=agent)
    level = data.pop("level", None)
    profile = b.profile
    audience = data.pop("audience", {})
    if for_other_viewer(b.pitch):
        profile = Profile(**audience)
    elif audience:
        profile = Profile(**(profile.model_dump() | audience))
    elif b.history_context and not (
        profile.age or profile.occupation or profile.interests
    ):
        # 个人画像独立于可提交的公共默认值。手填画像和指定受众始终优先。
        profile_path = Path(os.getenv("MUSEUM_PROFILE", ROOT / ".runtime/profile.json"))
        values = dict(PROJECT["profile"])
        if profile_path.is_file():
            try:
                values = Profile.model_validate(load(profile_path)).model_dump()
            except (OSError, ValueError):
                raise Blocked("本机画像无法读取，请检查 MUSEUM_PROFILE 或取消沿用本项目偏好。") from None
        if profile.level != "自动":
            values["level"] = profile.level
        profile = Profile(**values)
    if level:
        profile = profile.model_copy(update={"level": level})
    raw = {**b.model_dump(), **data, "profile": profile.model_dump(), "reuse": False}
    if for_other_viewer(b.pitch) or not b.history_context:
        raw.update(votes=[], history_context=False)
    if raw["style"] == "电影叙事":
        # 制作类型和是否执行渲染分别决定。可用微电影编剧，但预演绝不出片。
        raw["cinema"] = True
    if raw["question"] and b.topic_id:
        raise Blocked("已写明问题，不能再用推荐选题覆盖。")
    return Brief.model_validate(raw)


def _pinned(report, topic_id):
    """保留用户指定的题目。排序结果仍按原分保存，显示时只替换最后一个备选。"""
    if not topic_id:
        return None
    chosen = next((t for t in report["candidates"] if t["topic_id"] == topic_id), None)
    if not chosen:
        raise Blocked("已固定题目不再符合本轮依据或筛选范围。请取消固定后重新选题。")
    if chosen not in report["topics"]:
        report["topics"] = report["topics"][:2] + [chosen]
        return topic_id
    return None


def preview(b):
    """纯离线预览：无付费、无任务、无远端抓取、无知识库写入。"""
    worker = parse_pitch(b)
    if not subjects(worker.artifact) or worker.sources or worker.pages:
        raise Blocked("本机没有唯一适用的馆藏记录。请提交剧本任务先查证原文。")
    local = Agents("library", lambda *args: None)
    offline = worker.model_copy(update={"provider": "library", "cinema": False})
    pack = verify(retrieve(offline, agent=local), local)
    d = infer(offline, pack, local)
    _topics, report = recommend(worker, pack, d)
    held = _pinned(report, worker.topic_id)
    return {
        k: report[k]
        for k in (
            "mode",
            "status",
            "subject",
            "version",
            "topics",
            "signals",
            "weights",
            "hand_question",
            "matches",
            "feedback",
        )
    } | {
        "question": worker.question,
        "retained": held,
        "feedback_enabled": worker.history_context,
        "treatment": treatment_hint(worker, pack, d, report),
        "duration": worker.duration,
        "style": worker.style,
        "angle": worker.angle,
        "count": len(report["candidates"]),
        "provisional": True,
    }


def direct_notes(b, d, pack):
    angle = d["angle"]
    movie = d["style"] == "电影叙事"
    arc = {
        "工艺技术": "从一个能看到的结构障碍起步，比较改变前后，最后解释作用和无法断言的部分。",
        "艺术表现": "先让视线被一处轮廓吸引，再换距离和视角，回到全貌时让观众重新读懂它。",
        "历史沿革": "以物上痕迹发问，循证据还原事件先后，最后回到当下的观看者。",
        "民俗文化": "从日常动作切入，让人物称谓和处境逐步清楚，比较材料须明确对象。",
        "当代价值": "从展柜前的疑问进入，顺着物证的流转和当时的选择，落到今天能确认什么。",
    }[angle]
    notes = {
        "hook": "第一镜只提一个可见的反常细节。不要提前说完答案。",
        "arc": arc,
        "visual": "每镜有一个能指给观众看的对象。保持器形、左右关系与动作方向，关键动作完整入画。",
        "voice": "句长有变化。情绪由停顿、呼吸和重音传递，不把情绪指令读出来。",
        "ending": "用直接证据回答所有分问。让开场的物件最后一次出现时意义改变，不空泛升华。",
        "avoid": "不编造动机、结构或效果数值，不偷换主体、复述短引文或用人物反应遮盖实物动作。",
    }
    level = d.get("depth")
    if level == "入门":
        notes["voice"] += "术语第一次出现时用一句具体的口语说明。"
    elif level == "专业":
        notes["voice"] += "区分原始记载、可见事实和后来的解释，术语准确，争议要说明。"
    else:
        notes["voice"] += "允许专业词，先让观众看到对应细节，再给名称。"
    if movie:
        notes.update(
            arc="虚构普通人有一个具体选择，另一人有不同顾虑。动作改变局势后才给答案。"
            + arc,
            voice="对白要听见对方再回应。先想说却停住，再用动作或短句回应；结尾克制。",
        )
    if b.history_context:
        path = {"电影叙事": "movie", "艺术赏析": "art", "结构图解": "mechanism"}.get(
            d["style"], "archive"
        )
        notes["project"] = (
            PROJECT["preferences"][path] + " " + "".join(PROJECT["shared"])
        )
        notes["visual"] += " 禁止臆测表面缝隙、工艺、尺度、性能和隐蔽细节。"
        if movie:
            notes["visual"] += (
                " 保持写实电影光线与视线轴线。通过手、物、目光传递选择，保留发声时可见的口型。"
            )
        notes["avoid"] += " 不套用旧片分镜或素材，连续两镜不能只换说法。"
    return notes


def personalize(b, pack, d, agent, folder, log, check_scope):
    admitted = bool(pack.get("knowledge", {}).get("admission"))
    active = agent.current != "library"
    if b.question and not admitted and active:
        check_scope(b, pack, agent, folder)
    if b.suggest:
        log("source", "按同件核准命题筛题，计算画像相关性并去重")
        topics, report = recommend(b, pack, d, agent)
        save(folder / "recommendation.json", report)
        d["topics"] = topics
        if b.question:
            # 原问不受任何推荐项改写。题库近邻只能定位，分问答案仍要过本轮史审。
            d["intent"] = b.question
            d["related_evidence"] = [
                {"ids": t["evidence"], "score": t["score"]} for t in report["matches"]
            ]
        d["prefs"] = report["signals"]["affinity"]
        depth = report["signals"].get("depth")
        d["depth_level"] = ("入门", "进阶", "专业").index(depth) if depth else None
        d["depth_source"] = (
            "指定" if b.profile.level != "自动" else "估计" if depth else "未启用"
        )
        d["recommendation"] = {
            k: report[k] for k in ("status", "mode", "signals", "weights", "encoder")
        }
        if not b.question:
            if b.topic_id:
                topics = [
                    t for t in report["candidates"] if t["topic_id"] == b.topic_id
                ]
                if not topics:
                    raise Blocked("选定问题的依据已变化或不再获准，请重新预览。")
            report["checks"] = []
            for t in topics:
                candidate = deepcopy(pack)
                if active:
                    try:
                        # 分支审核不写正式档，失败候选不得污染下一题。
                        check_scope(
                            b.model_copy(update={"question": t["question"]}),
                            candidate,
                            agent,
                            None,
                        )
                    except Blocked:
                        if candidate.get("scope", {}).get("supported") is not False:
                            raise
                        report["checks"].append(
                            {
                                "topic_id": t["topic_id"],
                                "ok": False,
                                "reason": candidate["scope"]["reason"],
                            }
                        )
                        save(folder / "recommendation.json", report)
                        continue
                    scope = candidate["scope"]
                    # 逐项审查的核心与范围审查的铺垫合并，不缩成一两条，始终只取当次已批准编号。
                    scope["ids"] = list(dict.fromkeys([*t["evidence"], *scope["ids"]]))
                from .scriptdesk import AgendaGap

                trial = _topic_direction(b, deepcopy(d), t, report["signals"])
                trial["topics"] = [t] + [
                    x
                    for x in d["topics"]
                    if x != t
                    and x["topic_id"]
                    not in {c["topic_id"] for c in report["checks"] if not c["ok"]}
                ][:2]
                trial["reason"] = (
                    ("已选择" if b.topic_id else "自动选择")
                    + f" · {trial['angle']} / {trial['depth']}。"
                    + t["reason"]
                )
                try:
                    _prepare_direction(b, candidate, trial, agent, folder)
                except AgendaGap as exc:
                    report["checks"].append(
                        {
                            "topic_id": t["topic_id"],
                            "ok": False,
                            "stage": "agenda",
                            "reason": str(exc),
                        }
                    )
                    save(folder / "recommendation.json", report)
                    if b.topic_id:
                        raise
                    log(
                        "source",
                        "分问核验缺证，保留缺口并核对下一道候选 · " + str(exc)[:90],
                    )
                    continue
                pack.update(candidate)
                d.update(trial)
                report["checks"].append({"topic_id": t["topic_id"], "ok": True})
                report.update(
                    selected=t["topic_id"],
                    selection="confirmed" if b.topic_id else "auto_selected",
                )
                save(folder / "recommendation.json", report)
                log("source", "采用核准选题 · " + d["intent"])
                return
            else:
                raise Blocked(
                    "当前限定条件下没有通过核验的同件问题。请补充资料或指定可核实的提问。"
                )
    _prepare_direction(b, pack, d, agent, folder)


def _prepare_direction(b, pack, d, agent, folder):
    active = agent.current != "library"
    d["style"] = _style(b, pack, d, d["angle"])
    if b.history_context:
        d["preferences_version"] = PROJECT["version"]
    extra = orient(d)
    d["creative_brief"] = direct_notes(b, d, pack)
    if extra:
        d["creative_brief"]["visual"] = extra + d["creative_brief"]["visual"]
    if b.history_context:
        key = {"电影叙事": "movie", "艺术赏析": "art", "结构图解": "mechanism"}.get(
            d["style"], "archive"
        )
        d["creative_brief"]["arc"] = (
            PROJECT["preferences"][key] + d["creative_brief"]["arc"]
        )
    if b.question and b.style != "自动":
        d["reason"] = (
            f"保留原问，采用指定的{d['style']}。按{d['angle']}组织回答，{d['secondary']}作为补充。"
        )
    d["history_context"] = b.history_context
    if active and (not b.reuse or b.cinema):
        from .scriptdesk import prepare

        prepare(b, pack, d, agent, folder)
    save(folder / "dossier.json", pack)
