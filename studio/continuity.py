"""先明确观众想知道什么，再按实际播出的顺序复核整稿。"""

import json
import re

from . import prose
from .settings import Blocked


def focus(agent, brief):
    facts = brief["本段依据"]
    for _ in range(3):
        result = agent.ask(
            "提问拆解编剧",
            "把观众原问题拆成1至4个必须在结尾回应的核心问题，保留并列问法和关系方向。直接照用原问法，不能把材料里的答案或其他细节添入问题。"
            "不把背景或镜头风格扩写成额外问题。各点用一句具体短问句并给出能直接支持回答的核准编号。"
            "优先核对选题核心编号，不能把只提到同一对象而不能回答该问的编号列为依据。"
            '仅输出 {"points":[["要回答的子问题",["编号"]]]}。',
            {"原问题": brief["提问"], "依据": facts, "选题核心编号": brief.get("本题核心编号", [])},
            600,
        )
        rows = result.get("points") if isinstance(result, dict) else None
        if (
            isinstance(rows, list)
            and 1 <= len(rows) <= 4
            and all(
                isinstance(row, list)
                and len(row) == 2
                and isinstance(row[0], str)
                and len(row[0].strip()) >= 3
                and isinstance(row[1], list)
                and row[1]
                and all(isinstance(k, str) and k in facts for k in row[1])
                for row in rows
            )
        ):
            return {
                str(i): {"问题": q.strip(), "相关依据": list(dict.fromkeys(ids))}
                for i, (q, ids) in enumerate(rows, 1)
            }
    raise Blocked("未能把观众问题对应到核准事实。")


def anchors(lines):
    # 在纯讲解中，独立起句的人称代词跨切镜后很难凭听觉定位，特别是隔着引语。
    return [
        i
        for i, s in enumerate(lines, 1)
        if re.search(
            r"^[“「『]?(?:后来|随后|接着|接下来|此后|战后|当时|于是|这时|最终|然而|而|但)?[，、 ]?[他她](?!人|物|处|国|乡|方|日|者)",
            s,
        )
    ]


def _assessment(row, key, question, indexed):
    """只兼容字段名和单镜号的写法，不推测缺失结论、遗漏镜号或代写理由。"""
    if isinstance(row, dict):
        aliases = (
            ("status", "index", "reason"),
            ("结论", "镜号", "理由"),
            ("判断", "镜号", "理由"),
            ("状态", "镜号", "理由"),
        )
        for labels in aliases:
            if set(row) == set(labels):
                row = [row[label] for label in labels]
                break
    if not isinstance(row, list) or len(row) != 3:
        return None, "需要结论、镜号、理由三个字段"
    state, number, why = row
    if not isinstance(state, str) or state.strip() not in ("通过", "退回"):
        return None, "结论只填通过或退回"
    match = re.fullmatch(r"(?:第\s*)?([1-9]\d*)\s*镜?", str(number).strip())
    if not match or match[1] not in indexed:
        return None, "只填一个允许范围内的镜号，不填多个或范围"
    if not isinstance(why, str) or len(why.strip()) < 5:
        return None, "具体理由至少五字，须说明实际台词中的依据或错误"
    return dict(
        item=key,
        status=state.strip(),
        index=int(match[1]),
        quote=indexed[match[1]],
        reason=why.strip(),
        question=question,
    ), ""


def inspect_group(agent, role, policy, data, indexed, fields):
    accepted = {}
    pending = dict(fields)
    feedback = ""
    for _ in range(2):
        reply = agent.ask(
            role,
            policy + "输出一个JSON对象，每个检查项的值均为含三个字段的对象。结论填通过或退回，"
            "镜号只填整数，理由用12到70字说明原句中的证据或错误。"
            "顶层键必须且只能是："
            + "、".join(pending)
            + "。镜号只准取允许列表中的单个数字，不能是范围、编号列表或证据编号。退回定位到需修改的一镜。"
            "没有相关人物时，用第一句实际出现的主体说明为何没有人称歧义。不要附加整稿总评。",
            {
                **data,
                "逐镜原话": indexed,
                "必须逐项填写": dict(pending),
                "逐项字段": ["结论", "镜号", "理由"],
                "允许的镜号": list(indexed),
                "补审要求": feedback,
            },
            1350,
        )
        if isinstance(reply, dict) and len(reply) == 1:
            for wrapper in ("检查结果", "checks", "结果"):
                if isinstance(reply.get(wrapper), dict):
                    reply = reply[wrapper]
                    break
        if not isinstance(reply, dict) or set(reply).difference(pending):
            feedback = "每个检查项都必须作为顶层键，不能混入其他检查项"
            if hasattr(agent, "log"):
                agent.log("review", role + " · 顶层检查项不匹配，需补审 " + "、".join(pending))
            continue
        errors = {k: "缺少该项" for k in pending}
        for key, row in reply.items():
            result, error = _assessment(row, key, fields[key], indexed)
            if not result:
                errors[key] = error
                continue
            accepted[key] = result
            del pending[key]
        if not pending:
            break
        feedback = "只补审" + "，".join(k + "（" + errors[k] + "）" for k in pending)
        if hasattr(agent, "log"):
            agent.log("review", role + " · " + feedback)
    # 补审只请求残缺项，已定位的退回意见也必须保留。
    for key, question in pending.items():
        for _ in range(3):
            row = agent.ask(
                role,
                policy
                + '这次仅核对指定的一项。输出 {"status":"通过或退回","index":整数镜号,"reason":"具体证据和修改意见"}。'
                "镜号从提供的原话中只选一个，必须是单个阿拉伯数字。",
                {
                    "原问题": data["观众原问题"],
                    "核准事实": data.get("核准事实", {}),
                    "检查项": key,
                    "检查要求": question,
                    "逐镜原话": indexed,
                    "允许的镜号": list(indexed),
                    "补审要求": feedback,
                },
                650,
            )
            if isinstance(row, dict) and set(row) == {key}:
                row = row[key]
            result, error = _assessment(row, key, question, indexed)
            if result:
                accepted[key] = result
                break
            feedback = key + "，" + error
        else:
            raise Blocked(role + "未返回可定位的结论。" + feedback)
    return [accepted[k] for k in fields]


def review(agent, lines, brief, *, tail_cache=None):
    indexed = {str(i): s for i, s in enumerate(lines, 1)}
    points = brief["要点"]
    risky = anchors(lines)
    checks = inspect_group(
        agent,
        "全片叙事审稿员",
        "按听众实际听到的顺序通读整稿。人物指代：还原每次主语切换，检查他、其、此人、这位、后者、省略主语和引语说话者，"
        "听众不能查证据猜主语。多位候选、前镜换人、远隔多镜无明确先行词必须退回，说明要点名谁。"
        "叙事连贯：检查开头引入和前后镜衔接，跳步或突然倒叙、无依据因果、引文截短后不能支持事件、"
        "只堆事实缺少桥接应退回。明确回溯或有路标的转场允许。"
        "区分观看顺序与实物运动，沿着轮廓看向某处不代表实物运动。观感不得偷换为实物构造或成因。"
        "如果检查项含文学表现，听一遍开头到结尾：是否以具体可见的细节吸引人，视角或情绪是否有变化，"
        "收尾能否让人想起开头的观察。连续像报清单、堆空话或机械重复起句时，定位最需要修的一镜。"
        "要能指出观众在哪一镜因新细节改变第一印象，若只有逐条罗列没有转折则退回。"
        "前文已明确交代的身份无须在每次进入背景时重复介绍。区分确实听不懂的跳步和已经有承接的自然转场。"
        "情绪变化可以在收尾处完成，不以个人偏爱另一种顺序为由退稿。只定位实际问题。"
        "不要为追求抒情增添未经记载的历史人物、行动或心理。",
        {
            "观众原问题": brief["提问"],
            "核准事实": brief["本段依据"],
            "跨镜人称提醒": risky,
        },
        indexed,
        {
            "人物指代": "人物和动作能否唯一对应？",
            "叙事连贯": "前后镜的时间、逻辑和引文能否连起来？",
            **({"文学表现": "具体形象、节奏和情绪怎样引出最终答案？"} if "口播预算" in brief else {}),
        },
    )
    tail = {k: indexed[k] for k in list(indexed)[-3:]}
    # 片尾审稿员只接收末三镜。全片审稿仍逐版运行，不能复用另一段上下文的结论。
    tail_cache = {} if tail_cache is None else tail_cache
    key = (getattr(agent, "current", None), json.dumps([brief, tail], ensure_ascii=False))
    reused = key in tail_cache
    if not reused:
        tail_cache[key] = inspect_group(
            agent,
            "片尾回应审稿员",
            "只读实际播出的最后三镜。判断这三镜合起来是否用可理解的具体事实和关系回答观众原问题及各要点。"
            "原问题优先于拆解，若拆解遗漏重要问题也要退回。逐项指出末段哪句给出了什么答案，"
            "可以用归纳或呼应，不必复述每个细节。仅罗列孤立引文、复述问题、空泛赞美、停在无关细节都退回。"
            "核对预登记必答关系是否在各句中各自落地。若三镜共同作答，镜号填代表镜，理由指出其他两镜如何承接。"
            "核准事实只用于核对，答案必须出现在末三镜的实际台词里。不得假设前文已经代答。"
            "退回时指出应补足什么，避免要求无据细节。",
            {
                "观众原问题": brief["提问"],
                "核准事实": brief["本段依据"],
                "预登记必答": brief.get("预登记必答", []),
            },
            tail,
            {"回答" + k: v["问题"] for k, v in points.items()},
        )
    checks.extend({**row, "reused": reused} for row in tail_cache[key])
    for i in risky:
        if not any(
            x["item"] == "人物指代" and x["index"] == i and x["status"] == "退回" for x in checks
        ):
            checks.append(
                dict(
                    item="跨镜人称",
                    status="退回",
                    index=i,
                    quote=lines[i - 1],
                    reason="跨镜以人称代词起句。请根据实际动作点名人物，避免承接到前镜其他人物。",
                )
            )
    if re.search(r"[?？][”」』]?$", lines[-1]):
        checks.append(
            dict(
                item="片尾收束",
                status="退回",
                index=len(lines),
                quote=lines[-1],
                reason="请用有依据的陈述句明确回应问题，避免停在反问。",
            )
        )
    return checks


def repair(agent, lines, brief, checks, valid, history=()):
    if brief.get("逐镜主依据") and (brief.get("已核图版") or brief.get("故事分镜优化")):
        from .revisions import repair as repair_archive

        return repair_archive(agent, lines, brief, checks, valid, history)
    issues = [x for x in checks if x["status"] == "退回"]
    keys = sorted({str(x["index"]) for x in issues}, key=int)
    if not keys:
        return {}
    # 旧任务没有逐镜分配表，仅在连续两轮都没能修复同一个叙事过渡时联改前镜。
    # 有分配表的新任务由 revisions 根据每镜的独有事实选择修改对象。
    if brief.get("已核图版") and len(history)>=2 and not brief.get("逐镜主依据"):
        for x in issues:
            j = x["index"]
            if (j>1 and x["item"]=="叙事连贯" and "过渡" in x.get("reason","")
                    and all(j in r.get("edits",{}) or str(j) in r.get("edits",{}) for r in history[-2:])):
                keys.append(str(j-1))
        keys = sorted(set(keys), key=int)
    data = {
        **brief,
        "当前全片": dict(enumerate(lines, 1)),
        "退回意见": issues,
        "最近已退回的写法": [{i: row["lines"][i - 1] for i in row["edits"]} for row in history[-2:]],
        "只改这些镜号": keys,
        "本次逐镜允许的事实": {
            k: prose.cue(brief, k)
            if "片尾专用依据" in brief
            else brief.get("逐镜可讲内容", {}).get(k, ["参照本段依据"])
            for k in keys
        },
    }
    edits = {}
    if brief.get("已核图版"):
        data["末尾可简短呼应的开篇依据"] = {
            k: v
            for k, v in brief.get("本段依据", {}).items()
            if any(k in p["相关依据"] for p in brief.get("要点", {}).values())
        }
    if brief.get("故事分镜优化"):
        from .diction import notes

        data["全片文风提醒"] = notes(lines)
    for _ in range(3):
        pending = [k for k in keys if int(k) not in edits]
        data["只改这些镜号"] = pending
        data["退回意见"] = [item for item in issues if str(item["index"]) in pending]
        answer = agent.ask(
            "上下文修订编剧",
            "在原位置修复具体问题，先读前后两镜。人物切换点名，按行动次序串联，"
            "去重和回应问题必须同时完成。若中段提前讲了结尾，改中段为未说过的证据或引导，"
            "若有片尾专用依据，禁止中段复述。若同一中段镜多次被退回，把相邻两镜连起来写成两句话，前句保留主语和行动，后句转到另一层细节。"
            "相邻复述只删重复分句，保留有价值的新发现。末三镜修订仍以各自预留编号为核心。"
            "按末段回应分工逐项补足答案。首镜的问题不能在观察过渡镜再问一遍。"
            "因配音节奏扩写时只加听者的体验或有据的对比。严禁加新事实，尤其禁止写回已经判越界的细节。"
            "叙事动作是建议，逐镜允许的事实才是依据。有矛盾时删去未核准推断，不要顺着建议补足形态或因果。"
            "讲观看顺序不能写得像实物在移动。以具体细节带出主观感受，避免同一句式和话头反复出现，"
            "不能用‘因此、所以’把它归结为结构原因，不能用观感包裹无据的位置、开口、连接或不存在某物的断言。"
            "每镜以分配依据为主，末尾允许简短回扣开篇依据来回答原问。允许使用共用前提中的身份引出背景，缺过渡就在句首从前一段回到实物或进入时代。"
            "以具体的人和物作主语，明确保留专名。不写摄影操作、图版说明、抽象工作总结或让听众操作的指令。"
            "末三镜按顺序每镜回答不同一部分，不要三次重讲同一结论。若同一镜多次被退回，改用具体疑问、物件对照或不同的叙述次序。"
            "开头保留具体设问，不直接剧透答案；避免擅自补出用途或动机。"
            "不能拿简短引文代替动作依据。引文不完整时改用有证据的白话。"
            "末段把前文细节联系起来，用具体人物和动作回应原问题。不要添加动机。保留未出错的信息，"
            "保留文气，用具体动词和细节推动情感。遵守口播预算，尽量保留原句长度，扩写时优先满足退回字数。"
            "不照抄其他镜。只输出指定镜号为键、修改后的旁白为值的扁平JSON，每镜5至48字，通常30到40字。",
            data,
            1800,
            True,
        )
        if isinstance(answer, dict):
            for k in pending:
                item = answer.get(k)
                if not isinstance(item, str) or not valid(item) or item.strip() == lines[int(k) - 1]:
                    continue
                # 防止在两个早已退回的句子之间循环。保留纯标点修订的可能性。
                if any(
                    int(k) in old["edits"] and item.strip() == old["lines"][int(k) - 1]
                    for old in history
                ):
                    continue
                edits[int(k)] = dict(
                    line=item.strip(),
                    reason="；".join(x["reason"] for x in issues if x["index"] == int(k)),
                )
                data["当前全片"][int(k)] = item.strip()
            if len(edits) == len(keys):
                return edits
        data["补写要求"] = "逐一修改指定镜号，不能遗漏、超长或返回原句，也不要复用上轮已退回的句子。"
    raise Blocked("上下文修订未给出可用的完整替换稿。")
