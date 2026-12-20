"""档案片审稿交接。保留每条意见的原定位，只修改能解决问题的镜头。"""

import json
import re
from collections import defaultdict

from . import beats, prose
from .settings import Blocked


def writing_round(memory, task, lines):
    """跨历史复审轮次记住被退回的原话，不把未经复审的替代句算作通过。"""
    scope = json.dumps(
        [task.get(k) for k in ("对象", "提问", "本段依据", "逐镜主依据", "逐镜可讲内容", "已核图版")],
        ensure_ascii=False,
    )
    prior = task.get("已判越界，严禁重新写入", [])
    if not prior or memory.get("scope") != scope:
        memory.clear()
        memory.update(scope=scope, rejected=[])
    original = memory.get("last", ())
    for note in prior:
        i = note.get("镜")
        if not isinstance(i, int) or not 1 <= i <= len(lines):
            raise Blocked("史实返修意见没有对应的有效镜号。")
        old = original[i - 1] if len(original) == len(lines) else ""
        record = {"镜": i, "原因": note["原因"], "已退回原话": old if old != lines[i - 1] else ""}
        # 只保留明确被指出无据、确实出现在旧句中且没有被纠正句或核准事实使用的引文。
        # 不从泛泛的修改意见猜一个禁词表。
        proof = [*task.get("本段依据", {}).values(), lines[i - 1]]
        record["不可恢复片段"] = [
            phrase
            for phrase in re.findall(
                r"(?:未核准|未提到|未记载|没有提到|没有依据证明|原文未说|未说明)[：:、， ]*[“「『]([^”」』]{4,40})[”」』]",
                str(note["原因"]),
            )
            if phrase in old and all(phrase not in s for s in proof)
        ]
        if record not in memory["rejected"]:
            memory["rejected"].append(record)
    if not memory["rejected"]:
        return task
    return {**task, "已判越界，严禁重新写入": list(memory["rejected"])}


def _targets(checks, task, lines):
    """两镜重复且仅一镜承担新事实时，先修过渡。其他意见保持原镜号。"""
    gaps = set(task.get("中段观察过渡镜", []))
    assigned = task.get("逐镜主依据", {})
    targets = defaultdict(list)
    for check in checks:
        if check["status"] != "退回":
            continue
        src = check["index"]
        if not 1 <= src <= len(lines) or check.get("quote", lines[src - 1]) != lines[src - 1]:
            raise Blocked("退回的旁白与当前镜号原话不符，不能错位修订。")
        dst = src
        detail = {"原审镜号": src, "问题": check["item"], "原因": check["reason"][:180]}
        if check["item"] == "相邻语义" and check.get("pair"):
            a, b = check["pair"]
            if (
                src not in (a, b)
                or b != a + 1
                or not 1 <= a < b <= len(lines)
                or check["before"] != lines[a - 1]
                or check["after"] != lines[b - 1]
            ):
                raise Blocked("相邻审稿引文与当前版本不符。")
            detail["冲突镜对"] = [a, b]
            for gap, fact in ((a, b), (b, a)):
                if str(gap) in gaps and str(fact) in assigned:
                    dst = gap
                    detail["修订策略"] = (
                        f"只改第{gap}镜的过渡，撤去提前透露或重复的信息。保留第{fact}镜的独有事实。"
                    )
                    break
        check["repair_index"] = dst
        targets[dst].append(detail)
    return targets


def _prompt(task, lines, pending, targets, history, feedback):
    facts = task.get("本段依据", {})
    issues = task.get("已判越界，严禁重新写入", [])
    cards = {}
    for i in pending:
        k = str(i)
        recent = [row["lines"][i - 1] for row in history if i in row["edits"]]
        if i == 1:
            job = "只用原问中已知细节设问，不公布答案。"
        elif k in task.get("中段观察过渡镜", []):
            job = ("用一句新问题或一道观看线索接到下镜。说出下镜需要看的具体名词，"
                   "不要提前公布答案、重演观察步骤或重复属性。不能用‘另一处’‘轮廓’等空词代替具体物件。")
        elif k in task.get("片尾专用依据", {}):
            job = "结尾保留本镜预留的主语、关系与限定，和另两镜分担答案。"
        else:
            job = "保留有据的具体信息，删掉退回的部分。"
        ref = task.get("逐镜主依据", {}).get(k)
        assigned = task.get("逐镜可讲内容", {}).get(k) or (
            [facts[ref]] if ref in facts else prose.cue(task, k)
        )
        cards[k] = {
            "分工": job,
            "只可陈述": assigned,
            "需要解决": targets[i],
            "史审禁写": [x for x in issues if abs(x["镜"] - i) <= 1],
            "此前不合格的版本": recent[-2:],
            "本次补写原因": feedback.get(i, ""),
            "原口播字数": prose.units(lines[i - 1]),
        }
        if k in task.get("中段观察过渡镜", []):
            cards[k]["过渡镜"] = True
    data = {
        "文物": task.get("对象", ""),
        "观众原问题": task["提问"],
        "当前全片": dict(enumerate(lines, 1)),
        "只改这些镜号": list(cards),
        "逐镜工作": cards,
        "当前口播字数": sum(prose.units(line) for line in lines),
        "口播预算": task.get("口播预算", {}),
    }
    if task.get("故事分镜优化"):
        from .diction import notes

        data["全片文风提醒"] = notes(lines)
    if task.get("已核图版"):
        data["可见视角"] = sorted({r["view"] for r in task["已核图版"] if isinstance(r,dict)
                              and r.get("kind")=="实物摄影" and r.get("view")})
        data["转场限制"] = "只在现有视角内联系细节，不绕行、翻转、换面或讲拍摄安排。"
    if any(i > len(lines) - 3 for i in pending):
        data["末段必答"] = task.get("预登记必答", task.get("要点", {}))
        data["末三镜分工"] = {
            k: [facts[ref] for ref in refs if ref in facts]
            for k, refs in task.get("片尾专用依据", {}).items()
        }
    return data


def _problem(i, candidate, task, lines, history, valid):
    if not isinstance(candidate, str) or not valid(candidate):
        return "未给出可朗读的完整短句。含标点5至48字，不得口播编号。"
    normal = prose.letters(candidate)
    if task.get("已核图版"):
        from .view_promises import check
        conflicts=check([candidate],task["已核图版"])
        if conflicts:
            return conflicts[0]["reason"]
    if normal == prose.letters(lines[i - 1]):
        return "不可照抄原话或只改标点，须解决退回问题。"
    if any(i in row["edits"] and normal == prose.letters(row["lines"][i - 1]) for row in history):
        return "这句此前已被退回，换一种有效的连接或论述。"
    for row in task.get("已判越界，严禁重新写入", []):
        old = prose.letters(row.get("已退回原话", ""))
        if old and old in normal:
            return f"恢复了第{row['镜']}镜已退回的事实断言，请依据本镜材料重新写。"
        for phrase in row.get("不可恢复片段", []):
            if phrase in candidate and not re.search(
                r"(?:无法|未见|并非|不表示|不能|尚不清楚|是否)[^，。]{0,10}$",
                candidate.partition(phrase)[0],
            ):
                return f"重新加入了史审明确指出无据的「{phrase}」，请仅保留核准关系。"
    if any(normal == prose.letters(text) for j, text in enumerate(lines, 1) if j != i):
        return "照搬了另一镜的完整台词，须另写不同的信息。"
    for j in (i - 1, i + 1):
        if not 1 <= j <= len(lines):
            continue
        a, b = (lines[j - 1], candidate) if j < i else (candidate, lines[j - 1])
        repeated = beats.shared_clause(a, b)
        if repeated and repeated != task.get("对象"):
            return f"与第{j}镜复读「{repeated}」，删去该分句，保留本镜新内容。"
    return ""


_POLICY = (
    "只改逐镜工作中指定的旁白。先读当前全片，逐项解决问题，未指定的镜头已保留。"
    "原审镜号用于追溯，若与本次镜号不同，按修订策略修本次指定镜号。"
    "每镜只可陈述本镜所列材料，保留原有限定、关系、数量、专名和位置。前后镜只能衔接，不能借来当新事实。"
    "去重时删重复分句，不擅改有据的动作和主语。过渡镜不要复述前镜的结论或下镜的观察步骤。"
    "有歧义就点名人物。写观看路径要明确移动的是视线，不推导部件连接或运动。"
    "史审禁写和此前不合格版本仅供避错，禁止换词写回。不要用观感包装无据的结构、因果或经历。"
    "让具体名词和动词带出感受，避开全片文风提醒中的高频话头和填充句，别让同一种感叹贯穿每镜。"
    "长短服从全片口播预算，改短一镜时留意其他待修镜补足。收尾应连读成完整答案，各句不重复。"
    "只输出JSON对象，键仅为本次指定的镜号字符串，值为完整中文旁白，每句含标点5至48字。"
)


def repair(agent, lines, task, checks, valid, history):
    targets = _targets(checks, task, lines)
    if not targets:
        return {}
    text = list(lines)
    edits, feedback = {}, {}
    for _ in range(3):
        pending = sorted(set(targets) - edits.keys())
        from . import readtime
        limits=readtime.window(task,text,pending)
        data=_prompt(task, text, pending, targets, history, feedback)
        if limits:
            readtime.provision(data,limits,text)
        raw = agent.ask(
            "上下文修订编剧",
            _POLICY.split("只输出JSON对象")[0]+readtime.SETTING if limits else _POLICY,
            data,
            max(540, (275 if limits else 170) * len(pending)),
            True,
        )
        if not isinstance(raw, dict):
            raw = {}
        if limits:
            choices={}
            for i in pending:
                values=raw.get(str(i))
                valid_choices=[v.strip() for v in (values[:2] if isinstance(values,list) else [values])
                               if not _problem(i,v,task,text,history,valid)]
                if valid_choices:
                    choices[i]=valid_choices
            if choices:
                ok=readtime.select(text,choices,readtime.window(task,text,choices))
                raw.update({str(k):v for k,v in ok.items()})
        for i in pending:
            candidate = raw.get(str(i))
            error = _problem(i, candidate, task, text, history, valid)
            if error:
                feedback[i] = error
                continue
            text[i - 1] = candidate.strip()
            edits[i] = {
                "line": text[i - 1],
                "reason": "。".join(row["原因"] for row in targets[i]),
                "reviewed_indices": sorted({row["原审镜号"] for row in targets[i]}),
            }
            if limits:
                edits[i]["options"]=len(choices.get(i,[]))
                edits[i]["units"]=prose.units(text[i-1])
        if edits.keys() == targets.keys():
            return edits
    remaining = sorted(set(targets) - edits.keys())
    details = "，".join(f"第{i}镜{feedback[i]}" for i in remaining)
    raise Blocked("上下文修订未能逐项完成。" + details[:180])
