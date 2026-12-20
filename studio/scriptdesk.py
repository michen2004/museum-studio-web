"""针对新写稿的制作前讨论与成稿盲读。所有候选改写均先于独立史审。"""

import re
from copy import deepcopy
from difflib import SequenceMatcher

from .connect import ModelError
from .draftchecks import issues as draft_issues
from .draftchecks import spoken_text
from .settings import Blocked, save


class AgendaGap(Blocked):
    """分问仍缺证。只允许自动选题退回自己的候选池。"""


def prepare(b, pack, d, agent, folder):
    """把分问和条件关系明确交接给四幕导演。模型写的叙事笔记没有证据资格。"""
    facts = {x["id"]: x["claim"] for x in pack["approved"]}
    task = {
        "问题": d["intent"],
        "对象": pack["title"],
        "依据": facts,
        "限制": pack["limits"],
        "片型": d["style"],
        "创作约定": d["creative_brief"],
        "时长秒": b.duration,
        "讲解深度": d["depth"],
        "核心": d.get("selected_topic", {}).get("required", []),
    }
    if d.get("related_evidence"):
        task["检索索引_仅用于定位请逐条独立核实"] = [
            s["ids"] for s in d["related_evidence"]
        ]
    if task["核心"]:
        task["分问范围"] = (
            "按每项核准分问限定回答。问作用、调节对象或已知路径时，讲清材料直接支持的功能、来源与去向。"
            "不要自动追加连接工艺、精确开合方式或量化效果。若明确问及这些细节而材料不全，须原样退回。"
        )
    issue = ""
    for _ in range(2):
        raw = agent.ask(
            "答题与叙事统筹",
            "先审问句中的前提。只拆原问明示的分问，不得自行添加新问题，能一问说清就只列一项。各给最少的直接证据和一句答案方向，"
            "追问动机时只能解释在这份材料里起的作用，并明确个人心意无法证实，不可虚构第三个因果条件。"
            "不能用文物同类或常识填空。不知道实际结果的条件句只说假设，不许把可能变成现实。"
            "再按问题选一个观众看得见的开场细节及四幕推进方式。每幕只推进一件不同的事，"
            "第三幕改变理解或做出选择，第四幕给出前面没说完的答案。"
            "禁止新造可见部件、连接细节、转动方式、暗孔、缝隙、数值、因果、史料未载的后续事件。未证实的个人动机只作演绎。"
            '输出 {"required":[{"ask":"分问","ids":["编号"],"answer":"短答案方向"}],'
            '"hook":"一句视觉悬念","turns":["起","承","转","合"],"boundary":"最易误读的具体关系及禁止项"}。'
            '必答项有缺证时返回 {"required":[],"gap":"缺少什么"}。',
            dict(task, 校正=issue),
            1450,
        )
        rows = raw.get("required")
        turns = raw.get("turns")
        if rows == [] and raw.get("gap"):
            raise AgendaGap("主问题需要补证 · " + str(raw["gap"])[:240])
        if (
            isinstance(rows, list)
            and 1 <= len(rows) <= 4
            and all(
                isinstance(r, dict)
                and all(
                    isinstance(r.get(k), str) and 1 <= len(r[k].strip()) <= 130
                    for k in ["ask", "answer"]
                )
                and isinstance(r.get("ids"), list)
                and r["ids"]
                and all(isinstance(k, str) and k in facts for k in r["ids"])
                for r in rows
            )
            and isinstance(turns, list)
            and len(turns) == 4
            and all(isinstance(s, str) and s.strip() for s in turns)
        ):
            break
        issue = "须有完整四幕、非空分问和准确编号，禁止引用未核准编号。"
    else:
        raise ModelError("未得到可查证的分问清单")
    selected = d.get("selected_topic", {})
    core = selected.get("required") or rows
    core = [{"ask": r["ask"], "ids": r["ids"]} for r in core]
    d["required"] = core
    notes = d["creative_brief"]
    notes["hook"] = str(raw.get("hook", ""))[:74] + " " + notes["hook"]
    notes["arc"] = " → ".join(s[:32] for s in turns) + "。" + notes["arc"]
    notes["ending"] = notes["ending"] + " 核对：" + "/".join(r["ask"] for r in core)
    notes["avoid"] = str(raw.get("boundary", ""))[:86] + " " + notes["avoid"]
    if pack.get("scope") and pack["scope"]["supported"]:
        pack["scope"]["ids"] = list(
            dict.fromkeys(pack["scope"]["ids"] + [i for p in core for i in p["ids"]])
        )
        if pack.get("artifact_ref"):
            pack["scope"]["ids"] = list(facts)
        elif d["style"] == "电影叙事":
            # 条件、身份和时序等已核准背景可以用于交代故事，不充作直接答案。
            allowed = [
                x["id"] for x in pack["approved"] if x["kind"] in ("情境", "本体")
            ]
            pack["scope"]["direct_ids"] = list(pack["scope"]["ids"])
            pack["scope"]["context_ids"] = [
                x for x in allowed if x not in pack["scope"]["ids"]
            ]
            pack["scope"]["ids"].extend(pack["scope"]["context_ids"])
    save(folder / "agenda.json", {"required": core, "design": raw})


def outline(shots):
    return [
        [
            i,
            s["label"],
            s["kind"],
            s["evidence"],
            " ".join(l["speaker"] + "：" + l["text"] for l in s["lines"]),
            s.get("frame", ""),
            s.get("action", ""),
            s.get("camera", ""),
            s.get("motif", ""),
        ]
        for i, s in enumerate(shots, 1)
        if s["visual"] != "credit"
    ]


def similarities(shots):
    seen = []
    pairs = []
    for i, s in enumerate(shots, 1):
        if not s["lines"]:
            continue
        v = re.sub(r"[^\u4e00-\u9fff\d]", "", s["lines"][0]["text"])
        for j, old in seen:
            if (
                min(len(old), len(v)) >= 8
                and SequenceMatcher(None, old, v).ratio() > 0.66
            ):
                pairs.append([j, i])
        seen.append((i, v))
    return pairs


def edit(shots, pack, d, agent, folder, mode, *, advice=""):
    """回传异动镜而非重写所有提示。绝不准改演员、实物轨迹、镜号或来源库。"""
    if mode not in ("新写四幕", "原创微电影") or pack.get("artifact_ref"):
        return
    facts = {x["id"]: x["claim"] for x in pack["approved"]}
    if mode == "原创微电影" and pack.get("scope"):
        facts = {k: v for k, v in facts.items() if k in pack["scope"]["ids"]}
    data = {
        "问题": d["intent"],
        "分问": d.get("required"),
        "边界": pack["limits"],
        "核准": facts,
        "影片": outline(shots),
        "硬性退回": draft_issues(shots, pack),
        "疑似复述": similarities(shots),
        "制作约定": d["creative_brief"],
        "上次退回": advice,
    }
    if mode == "原创微电影":
        from .echoes import for_shots

        data["跨幕相似与证据集中"] = for_shots(shots)
    if pack.get("case") == "jar":
        from .explain import GEOMETRY

        data["实验约定"] = GEOMETRY
    if mode == "新写四幕":
        from .cutlogic import ending_pairs
        data["理解顺序"] = (
            "已经引出的问题直接推进答案，不在相邻两镜换个说法又问一遍。"
            "若出现指向某处的说明箭头，本镜要说清谁沿什么抵达哪里，不能只说去向在这里。"
            "一句里区分物体本身与它的投影。不要把角度与对应的投影变化值拆开去讲。"
            "若最后回到开场，先核对已回答观众问到的每个部分，再落到日常感受。"
        )
        from .claim_limits import guidance,roles
        data["作用与原理"] = guidance(facts)
        data["依据范围"] = roles(facts)

        data["结尾同量词复现"] = ending_pairs(shots)
        data["收尾要求"] = (
            "检查同量词是否在短时间重复回答同一问题。只在结尾完整回应一次，另一镜改为未做过的观察或转折。比较不同条件时可以重复相同术语。"
        )
    problem = ""
    for _ in range(3):
        raw = agent.ask(
            "全稿声画统稿",
            "读完全部镜头。每行是镜号、标题、类型、证据、说话人及台词、构图、动作、机位。找出有实质问题的镜头并合并修改。"
            "核查口播与画面逐项对应，物体结构、条件的两条分支、人物所在地点、递送方向、未确定结果不能臆造。"
            "只修复错别字、真正的结论重复、逻辑跳步和画面不符。读图的邀请合法。上句因呼吸换镜、下句才说完时，无需在每镜补齐完整事实。"
            "若已把整组条件说全，后面只需用一个动作或一句生活化回应体现后果，不能为过审核把完整条件追加到不同台词。"
            "相似项中只改真正空转的解释，保留情绪呼应。不要把问安、商量的过程反复写成概述。"
            "删除无据细节要同时改掉画面和命名；用可见细节或可证对比替代，不得换成人脸。最后几镜要正面回答分问。"
            "完成所有硬性退回。电影人物说真实口语，多听少讲，保留具体选择与迟疑。line 不含说话人的名字前缀或冒号。"
            "非电影解说已完成全稿节奏分配，不要把句子改成提纲、幕后说明，不要破坏连读时的呼吸和节拍。"
            "保留有感染力的口语。不带来新史实的生活联想、邀请、日常比喻，不必改成术语。问题问为何时，明确给出有证据的理由，不能只并列复述。"
            "只输出硬性退回和有实质错误的镜号。优先保留原句和原有分镜关系，切忌为每个镜头补齐整段历史结论。"
            "除非明确有问题，绝不改写。若有上次退回，集中修复这些问题，保留已经通过的部分。"
            "顺序、说话人和镜头类型不得变动。每条给完整修订台词与必要编号。电影台词不超过32字，其他讲解不超过42字，含标点。"
            '输出 {"changes":[{"index":1,"reason":"短因","line":"可播台词","ids":["依据编号"],'
            '"label":"简短镜名","frame":"起幅","beats":["开始神态或物件","具体变化","落幅"],"tone":"语气"}]}。'
            "若画面和表演不用改，可省略label、frame、beats、tone。无问题返回空数组。",
            dict(data, 格式修正=problem),
            min(7600, 700 + len(shots) * 260),
            True,
        )
        changes = raw.get("changes")
        try:
            if not isinstance(changes, list):
                raise TypeError("缺少 changes")
            fresh = deepcopy(shots)
            used = set()
            for row in changes:
                n = int(row["index"])
                if not 1 <= n <= len(shots) or n in used:
                    raise ValueError("镜号错误或重复")
                used.add(n)
                s = fresh[n - 1]
                if s.get("plate") or s["visual"] == "credit" or len(s["lines"]) != 1:
                    raise ValueError(f"第{n}镜不可更改")
                ids = row["ids"]
                pure_act = (
                    mode == "原创微电影"
                    and s.get("actor")
                    and s["kind"] == "演绎"
                    and not s["evidence"]
                    and not s.get("key_action")
                )
                if (
                    not isinstance(ids, list)
                    or (not ids and not pure_act)
                    or not all(isinstance(x, str) and x in facts for x in ids)
                ):
                    raise ValueError(
                        f"第{n}镜依据不正确，须使用核准编号，不可删去已有事实的依据"
                    )
                line = spoken_text(row["line"], s["lines"][0]["speaker"])
                if not 3 <= len(line) <= (
                    38 if mode == "原创微电影" else 46
                ) or re.search("[a-zA-Z()（）]", line):
                    raise ValueError(
                        f"第{n}镜「{line[:62]}」共{len(line)}字，不能超长或有舞台提示，请精简"
                    )
                s["evidence"] = list(dict.fromkeys(ids))
                if (
                    mode == "原创微电影"
                    and line != s["lines"][0]["text"]
                    and not row.get("tone")
                ):
                    s["lines"][0]["retime"] = True
                s["lines"][0]["text"] = line
                for key, limit in [("label", 14), ("frame", 240)]:
                    if row.get(key):
                        if (
                            not isinstance(row[key], str)
                            or not 2 <= len(row[key]) <= limit
                        ):
                            raise ValueError(f"第{n}镜{key}长度有误")
                        s[key] = row[key]
                if row.get("beats"):
                    beats = row["beats"]
                    if (
                        mode == "新写四幕"
                        and isinstance(beats, list)
                        and len(beats) == 2
                        and all(isinstance(v, str) for v in beats)
                    ):
                        beats = [s["frame"], *beats]
                    if (
                        not isinstance(beats, list)
                        or len(beats) != 3
                        or any(
                            not isinstance(z, str) or not 2 <= len(z) <= 80
                            for z in beats
                        )
                    ):
                        raise ValueError(f"第{n}镜请给出三个短动作，每个2至80字")
                    s.update(
                        beats=beats,
                        action="。".join(z.rstrip("。") for z in beats) + "。",
                    )
                if mode == "原创微电影":
                    if isinstance(row.get("tone"), str) and row["tone"]:
                        s["lines"][0]["tone"] = row["tone"][:80]
                    s["seconds"] = max(5.9, min(9.6, 3 + len(line) * 0.249))
            for s in fresh:
                for l in s["lines"]:
                    l["text"] = spoken_text(l["text"], l["speaker"])
            if mode == "原创微电影":
                from .cinema.drama import reblock

                reblock(fresh, folder)
            hard = draft_issues(fresh, pack)
            if hard:
                raise ValueError("。".join(hard))
            save(
                folder / ("editor-return.json" if advice else "editor-first.json"), raw
            )
            shots[:] = fresh
            return
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            problem = str(exc)[:360]
            save(
                folder
                / (
                    "editor-reject-"
                    + str(len(list(folder.glob("editor-reject-*.json"))))
                    + ".json"
                ),
                {"problem": problem, "reply": raw},
            )
    raise Blocked("声画统稿未通过检查 · " + problem)


def joint_repair(shots, pack, d, agent, folder, problems):
    """联改解说的镜名、画面、口播，不能直接采纳任一审查人的替词。"""
    before = deepcopy(shots)
    advice = [
        "上一轮事实复核退回。请对照原命题核实每个理由，建议替词本身不是证据。"
        "必须同步处理被删道具的前后照应、旧镜名、旧构图和旧动作。"
        "保留提问和叙事推进，不得用几句完全相同的事实陈述填满不同镜头。"
    ]
    for problem in problems:
        advice.append(f"第{problem['index']}镜 " + str(problem.get("reason", ""))[:280])
    edit(shots, pack, d, agent, folder, "新写四幕", advice=advice)
    ref = folder / "editor-return.json"
    if ref.exists():
        from .settings import load

        n = len(list(folder.glob("fact-repair-*.json"))) + 1
        save(
            folder / f"fact-repair-{n}.json",
            {"review": problems, "response": load(ref)},
        )
    if before == shots:
        raise Blocked("审核指出的解说或画面没有得到修订，保留原退回记录。")


def assess_objections(rows, pack, raw, agent):
    """复查盲读中提出的连续性异议。不更改原答题结论、史审或逐项依据要求。"""
    flags = raw["issues"]
    if not flags or not any(r[2] == "演绎" for r in rows):
        return list(flags)
    facts = {x["id"]: x["claim"] for x in pack["approved"]}
    review = agent.ask(
        "剧本争议复核",
        "先读完整镜头和场所。逐项审查盲读员报告的异议。每条默认为保留，只有当原话与命题明确证明异议本身误读，才能给出误读。"
        "分清不同场景的交叉剪辑、人物所知与客观条件、收件人与问候对象、假设与实际。不能用旁白替前文矛盾解围。"
        "剧情不清晰、有歧义、遗漏答案、没有直接证据、解释依赖猜测均保留。不可把史料作为观众已经听见的台词。"
        "误读必须列出争议本镜和足以排除异议的另外一镜，逐字引用两镜各至少四字，并引用与其中至少一镜挂接的事实及原文片段。"
        '按顺序返回 {"verdicts":[{"n":1,"result":"保留或误读","clips":[[镜号,"原话"],[镜号,"原话"]],"fact":"编号","anchor":"命题原文","why":"原句之间是什么关系，对应哪条依据"}]}。',
        {"异议": list(enumerate(flags, 1)), "完整稿": rows, "核准命题": facts},
        min(4600, 600 + len(flags) * 430),
    )
    decisions = review.get("verdicts")
    raw["original_issues"] = list(flags)
    raw["objections"] = decisions
    raw["overruled"] = []
    if not isinstance(decisions, list) or len(decisions) != len(flags):
        return list(flags)
    rest = []
    by_number = {r[0]: r for r in rows}
    for i, (problem, v) in enumerate(zip(flags, decisions, strict=True), 1):
        try:
            fault_indices = {int(x) for x in re.findall(r"(?:第|镜)\s*(\d+)", problem)}
            clips = v["clips"]
            anchors = {
                j
                for j, phrase in clips
                if type(j) is int
                and isinstance(phrase, str)
                and len(phrase.strip()) >= 4
                and j in by_number
                and phrase in by_number[j][4]
            }
            fact = v["fact"]
            justified = (
                v["n"] == i
                and v["result"] == "误读"
                and len(anchors) == len(clips)
                and len(anchors) >= 2
                and bool(fault_indices & anchors)
                and isinstance(v["why"], str)
                and len(v["why"].strip()) >= 12
                and fact in facts
                and any(fact in by_number[n][3] for n in anchors)
                and isinstance(v["anchor"], str)
                and len(v["anchor"].strip()) >= 5
                and v["anchor"] in facts[fact]
            )
        except (ValueError, TypeError, KeyError):
            justified = False
        if justified:
            raw["overruled"].append(i)
        else:
            rest.append(problem)
    return rest


def supporting_quotes(shots, pack, part, reply, missing, agent, *, question=""):
    """盲读只列出最直接的答案镜时，逐项核对未列出的前提。只允许已有证据的实际原话。"""
    facts = {f["id"]: f["claim"] for f in pack["approved"]}
    candidates = {
        i: {"台词": " ".join(l["text"] for l in s["lines"]), "编号": s["evidence"]}
        for i, s in enumerate(shots, 1)
        if s["lines"] and missing.intersection(s["evidence"])
    }
    if not candidates or not missing <= set(facts):
        return []
    direct = {
        i: " ".join(l["text"] for l in shots[i-1]["lines"])
        for i in reply.get("shots",[]) if type(i) is int and 1<=i<=len(shots)
    }
    res = agent.ask(
        "分问引文核对",
        "盲审员已听到直接回答。核查其余前提是否在其他镜头里说清，禁止用画面、常识或资料代替实际口播。"
        "仅当原句确实陈述该事实且与回答有关系时给出镜号、完整连续引文和联系，不能只摘共同名词。"
        "分问是标签，可能略去原问的后半句。以完整观众原问为准。引文可说明直接答案的部位、位置前提，"
        "也可接着说明它怎样回应原问中的辨认、用途或意义。逐项对照候选口播，若只提问或只在编号里出现，不得补入。"
        "请逐字复制原句，保留句中标点，不能把资料中的句子误当成台词。"
        '输出 {"links":[{"id":"编号","shot":1,"quote":"四字以上原话","why":"与回答的关系"}]}。缺失则略去该编号。',
        {
            "分问": part["ask"],
            "观众原问":question or part["ask"],
            "直接回答原话":direct,
            "已听到的回答": reply["reason"],
            "缺少定位的依据": {k: facts[k] for k in sorted(missing)},
            "可用口播": candidates,
        },
        1200,
    )
    rows = res.get("links")
    if not isinstance(rows, list):
        return []
    confirmed = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        k, n, q, w = [row.get(x) for x in ("id", "shot", "quote", "why")]
        if (
            isinstance(k, str)
            and k in missing
            and type(n) is int
            and n in candidates
            and k in candidates[n]["编号"]
            and isinstance(q, str)
            and len(q.strip()) >= 4
            and q in candidates[n]["台词"]
            and isinstance(w, str)
            and len(w.strip()) >= 6
        ):
            confirmed[k] = {"id": k, "shot": n, "quote": q, "why": w}
    return list(confirmed.values())


def readback(shots, pack, d, agent, folder, attempt, *, seconds=None):
    """不把拟定答案提供给盲审，强制定位到最后一版台词。"""
    required = d.get("required") or []
    if not required:
        return []
    rows = outline(shots)
    result = None
    for _ in range(2):
        check = agent.ask(
            "观众问题终审",
            "以没读过资料的观众身份，只按实际说出的台词判断每个分问有没有明确答案。不得用镜头标题或参考资料代答。"
            "答案允许分散在多镜，须逐项给出能听出答案的全部镜号。另查是否有实质性的相邻复述、条件关系倒置、"
            "人物称谓错置、所说主体与画面冲突、关键动作被替换。文学呼应、悬念与揭晓不算复述。"
            "连读查代词首次所指、不同实物之间的偷换、实验前提和由模型反推实物的越界。"
            "只检查最后五镜内相同数字、相同对象、相同关系的重复报数。给出实例后再说明一般规律是知识增量，不能当原样报数。"
            "首尾呼应、引句呼应、不同条件下的比较除外。画面问题须逐字核对当前镜名、台词与图示，不能要求绘制未在口播中出现的对象。"
            "只返回有证据的严重问题，解释原词和镜号。最后一幕要使主问题得到回应，无需照念提问。"
            '返回 {"answers":[{"n":1,"covered":true,"shots":[1,2],"reason":"观众实际听到的结论或缺口"}],"issues":["具体问题"]}。'
            "不同场所的交叉剪辑不是一场对话，收信人、写信人、问候对象可为不同人物，沟通意图和交易前提可同时成立。"
            "按原句判断，禁止从一声称呼擅推身份。有异议明确指出是哪两句相互否定。"
            "n 是从1起的分问编号，每个分问恰好一次。镜头行依次是镜号、镜名、类型、编号、人声、画面、动作、机位和场所。",
            {
                "原问": d["intent"],
                "分问": [[i, r["ask"]] for i, r in enumerate(required, 1)],
                "镜头": rows,
            },
            1650,
        )
        answers = check.get("answers")
        if (
            isinstance(answers, list)
            and len(answers) == len(required)
            and isinstance(check.get("issues"), list)
            and all(isinstance(x, str) and x.strip() for x in check["issues"])
            and all(
                isinstance(r, dict)
                and r.get("n") == i
                and isinstance(r.get("covered"), bool)
                and isinstance(r.get("reason"), str)
                and r["reason"].strip()
                and isinstance(r.get("shots"), list)
                and all(
                    type(z) is int and z in {a[0] for a in rows} for z in r["shots"]
                )
                for i, r in enumerate(answers, 1)
            )
        ):
            result = check
            break
    if result is None:
        raise ModelError("分问终审未能逐项返回有效结论")
    issues = assess_objections(rows, pack, result, agent) + draft_issues(shots, pack)
    if seconds:
        from .narration_track import feedback

        issues.extend(feedback(shots, seconds))
    for part, reply in zip(required, result["answers"]):
        links = {
            k
            for i in reply["shots"]
            if shots[i - 1]["lines"]
            for k in shots[i - 1]["evidence"]
        }
        reply["ask"] = part["ask"]
        missing = set(part["ids"]) - links
        if missing and reply["covered"] and reply["shots"]:
            extra = supporting_quotes(shots, pack, part, reply, missing, agent, question=d["intent"])
            if extra:
                reply["direct_shots"] = reply["shots"][:]
                reply["supporting_quotes"] = extra
                reply["shots"] = sorted(
                    set(reply["shots"]) | {r["shot"] for r in extra}
                )
                # 同一镜可能另挂并未通过引文复核的编号。只补入有原句的那一项。
                links.update(r["id"] for r in extra)
        reply["evidence"] = sorted(links)
        if not reply["covered"] or not reply["shots"]:
            issues.append(part["ask"] + " · " + reply["reason"])
        elif not set(part["ids"]) <= links:
            issues.append(
                part["ask"]
                + " · 答案镜缺少匹配的直接依据 "
                + ",".join(sorted(set(part["ids"]) - links))
            )
    from .reading_notes import transcript_key

    result.update(
        issues=issues,
        question=d["intent"],
        attempt=attempt,
        passed=not issues,
        transcript=transcript_key(shots),
    )
    save(folder / f"answer-audit-{attempt}.json", result)
    save(folder / "answer-audit.json", result)
    return issues
