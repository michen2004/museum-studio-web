"""档案片的叙事设计及逐对审稿。审核意见与实际播放的两句绑定。"""

import json
import re

from . import prose
from .settings import Blocked


def arc(agent, task):
    stages = ("悬念", "发现", "转折", "余韵")
    for _ in range(2):
        reply = agent.ask(
            "故事构思编剧",
            "给非虚构影片设计一条悬念线。找观众会误以为看懂、再因一个细节改变感受的瞬间。"
            "以可见动作开场，中段有一个出乎意料的对照，片尾揭晓后回到同一瞬间，让它有新的意味。"
            "只给写法，不写台词，不补剧情、因果、人物经历。"
            "只返回四个键悬念、发现、转折、余韵，每个值是16至45字的写作建议。",
            {
                "提问": task["提问"],
                "观察材料": task["中段只可用"],
                "视角": task.get("主视角"),
                prose.STYLE_REFERENCE: prose.style_notes(task),
            },
            600,
            True,
        )
        if isinstance(reply, dict) and all(
            isinstance(reply.get(k), str) and 5 <= len(reply[k]) <= 65 for k in stages
        ):
            return {k: reply[k] for k in stages}
    return dict(
        zip(
            stages,
            [
                "由一个未完成的动作发问",
                "让眼睛追到第二个细节",
                "变换观察位置，让第一眼的判断产生变化",
                "以新的答案返回开场的形象",
            ],
        )
    )


def shared_clause(a, b):
    """抓重复的完整陈述分句，问题和专名仍由语义审核判断。"""
    if "？" in a or "?" in a:
        return ""
    parts = re.split(r"[，,。；：！!?？]", a)
    return next((v for v in parts if len(v) >= 8 and v in b), "")


def echoed_statements(lines, task):
    """逐字相同的长陈述即使被别的句子包住，也不能在别处再播。问答和专名例外。"""
    title = prose.letters(task.get("对象", ""))
    seen = {}
    reported = set()
    for j, line in enumerate(lines, 1):
        for sentence in re.findall(r"[^。！？!?]+[。！？!?]?", line):
            if sentence.endswith(("？", "?")):
                continue
            # 比对完整句和长分句，避免把纯名词、角色称呼、引文署名当成行动。
            fragments = [prose.letters(t) for t in re.split("[，,；;]", sentence)]
            if len(fragments) > 1 and all(fragments):
                fragments.append(prose.letters(sentence))
            for key in fragments:
                if (
                    len(key) < 10
                    or key == title
                    or not re.search(
                        r"是|有|在|为|从|让|把|到|着|了|过|被|将|见|成|作|向|能|可|用|记|写|铸|刻|饰|呈|戴|置|于|随|经|仍",
                        key,
                    )
                ):
                    continue
                if key not in seen:
                    seen[key] = j
                    continue
                i = seen[key]
                if j == i + 1:  # 相邻镜有独立的审稿记录，避免给编剧两份冲突意见。
                    continue
                target = i if i <= len(lines) - 3 < j else j
                if target in reported:
                    continue
                reported.add(target)
                origin = "本镜两次" if i == j else f"第{i}、{j}镜都"
                yield dict(
                    item="原句复读",
                    status="退回",
                    index=target,
                    quote=lines[target - 1],
                    reason=f"{origin}讲了「{key}」。只保留一次，改第{target}镜，增加不同的有据细节或过渡。",
                )


_DETAIL = (
    "按分句查重。只查第二句里有无哪怕一个独立分句已被第一句讲过。先看第二句开头，再逐项往后找。"
    "只要一个分句复述前句某个动作、属性或关系，就判重复并摘出那两个最相似的原文片段。"
    "即使第二句别处有新信息也判重复，明确建议只删重复部分。不要挑两个不同的分句证明有新内容。"
    "只沿用名词承接新动作、提出问题再回答、首次把细节综合为新关系，且没有复述分句，才判新增。"
    "区分物件的真实位置和观众的观看顺序。仅有同名部位或地点短语重现，尚不足以证明同一关系重复；"
    "但反复让目光停在同一处、只换形容词且没有新发现，仍应退回。"
)
_CITATIONS = (
    '每对结论格式为 {"判断":"重复或新增","前句片段":"连续原文","后句片段":"连续原文","理由":"具体解释"}，'
    "片段各至少两个字，不得改写。"
)


def _confirmed(row, a, b):
    if not isinstance(row, dict):
        return None
    verdict, left, right, why = [row.get(k) for k in ("判断", "前句片段", "后句片段", "理由")]
    if (
        verdict in ("重复", "新增")
        and all(isinstance(t, str) and len(t.strip()) >= 2 for t in (left, right, why))
        and left in a
        and right in b
    ):
        return verdict, f"“{left}”与“{right}”，{why}"
    return None


def confirm(agent, a, b, distant=False):
    """必须同时定位两段原文。批量补审失败时仍使用单对输入。"""
    data = {"前句": a, "后句": b}
    for _ in range(3):
        r = agent.ask(
            "跨段复述复核员" if distant else "相邻复述复核员",
            (
                "这两句相隔多镜，判断后镜是否只复述同一信息。只有换个说法重讲旧事才判重复。"
                "若后镜用了前文要素建立具体的新关系，或者从设问转向解答，属于有效回扣，判新增。"
                if distant
                else _DETAIL
            )
            + "只输出单个结论。"
            + _CITATIONS,
            data,
            450,
        )
        checked = _confirmed(r, a, b)
        if checked:
            return checked
        data = {**data, "补审要求": "前句片段和后句片段必须分别从对应原句逐字截取，不得改标点或混用。"}
    raise Blocked("相邻复述复核未能在原句中定位两处引文。")


def _confirm_pairs(agent, lines, ids, batch):
    """每对仍逐字验证各自引文；漏项、串引和无效理由只补审该对。"""
    checked = {}
    for start in range(0, len(ids), 4):
        group = ids[start : start + 4]
        if batch and len(group) > 1:
            payload = {str(i): {"前句": lines[i - 2], "后句": lines[i - 1]} for i in group}
            result = agent.ask(
                "相邻复述复核员",
                _DETAIL + "每对独立，只能对应本对前句和后句，不能借用其他组的原话。"
                "输出顶层键为所列后镜号的JSON对象。" + _CITATIONS,
                {"逐对核对": payload},
                450 * len(group),
            )
            if isinstance(result, dict) and not set(result).difference(payload):
                for i in group:
                    row = _confirmed(result.get(str(i)), lines[i - 2], lines[i - 1])
                    if row:
                        checked[i] = row
        for i in group:
            if i not in checked:
                checked[i] = confirm(agent, lines[i - 2], lines[i - 1])
    return checked


def _inspect(agent, lines, nums):
    pending = {str(i): [lines[i - 2], lines[i - 1]] for i in nums}
    accepted = {}
    for attempt in range(2):
        data = {"后镜号与相邻两句": dict(pending)}
        if attempt:
            data["补审要求"] = "只复核本次列出的后镜号。每项用新增或重复开头，分隔符后写具体内容。"
        result = agent.ask(
            "相邻镜头语义审稿员",
            "逐对独立听相邻两句。每组的键是后镜号，判断后句是否把前句的动作、同一关系或结论换词再说。"
            "完整复述后仅补比喻、程度、空泛评价或观看指令也退回。若重复一个完整分句再补新信息，指出只删哪部分。"
            "用必要的名词承接新动作、设问再作答、从细节推到有据的新关系允许。"
            "只输出与输入后镜号完全相同的键，各值是一个字符串，通过写成“新增｜具体新增信息”，复述写成“重复｜哪一小句重复了什么”。",
            data,
            900,
        )
        if isinstance(result, dict) and not set(result).difference(pending):
            for k, value in result.items():
                m = re.fullmatch(r"(新增|重复)[｜|:：]\s*(.{3,180})", str(value).strip())
                if m:
                    accepted[int(k)] = (m[1], m[2])
                    del pending[k]
        if not pending:
            return accepted
        if len(nums) > 1 and len(pending) == 1:
            break
    if len(nums) == 1:
        raise Blocked(f"第{nums[0]}镜未得到有效相邻语义复核。")
    for k in pending:
        accepted.update(_inspect(agent, lines, [int(k)]))
    return accepted


def adjacent(agent, lines, task, flagged_pairs=(), *, cache=None):
    # 缓存局限于同一编审任务。两次实际复核输入必须一致，新增争议也会重新触发原句核对。
    cache = {} if cache is None else cache
    context = json.dumps(task, ensure_ascii=False)

    def cache_key(i):
        return (
            getattr(agent, "current", None),
            context,
            len(lines),
            i,
            lines[i - 2],
            lines[i - 1],
            i in flagged_pairs,
        )

    verdicts = {}
    keys = {i: cache_key(i) for i in range(2, len(lines) + 1)}
    pending = [i for i, key in keys.items() if key not in cache]
    for start in range(0, len(pending), 6):
        verdicts.update(_inspect(agent, lines, pending[start : start + 6]))
    disputed = []
    checks = []
    for i, (kind, why) in sorted(verdicts.items()):
        same = shared_clause(lines[i - 2], lines[i - 1])
        if same and same != task.get("对象"):
            verdicts[i] = "重复", "重复分句“" + same + "”"
        elif (
            kind == "重复"
            or i in flagged_pairs
            or len(
                set(re.findall(r"(?=(\w\w))", lines[i - 2]))
                & set(re.findall(r"(?=(\w\w))", lines[i - 1]))
            )
            >= 2
        ):
            disputed.append(i)
    verdicts.update(_confirm_pairs(agent, lines, disputed, bool(task.get("已核图版"))))
    for i, key in keys.items():
        reused = i not in verdicts
        if not reused:
            cache[key] = verdicts[i]
        kind, why = cache[key]
        fix = i - 1 if i == len(lines) - 2 and kind == "重复" else i
        checks.append(
            dict(
                item="相邻语义",
                status="退回" if kind == "重复" else "通过",
                index=fix,
                quote=lines[fix - 1],
                pair=[i - 1, i],
                reused=reused,
                before=lines[i - 2],
                after=lines[i - 1],
                reason=f"第{i - 1}、{i}镜，{kind}：{why}"
                + (f"。改第{fix}镜，删去重述，保留新信息，另辟观察角度。" if kind == "重复" else ""),
            )
        )
    return checks
