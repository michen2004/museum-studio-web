"""将事实和观看者的感受分开写。引导语中用一个占位符，程序原位放回审核过的短句。"""

import re
from .prose import STYLE_REFERENCE, units, pacing, style_notes
from .settings import Blocked

MARK = "◆"


def bases(task):
    slots = task["逐镜可讲内容"]
    phrases = {}
    previous = None
    for k in task["镜号"]:
        facts = slots.get(k, [])
        text = "。".join(v.rstrip("。") for v in facts)
        # 同一主语承接时允许省略指示短语，绝不删减动作、范围及数量。
        subject = re.match(
            r"^此([一-鿿])(?=身|左|右|两|头|额|面|腹|背|口|张|双|袒|着|足|高|宽|长|重)",
            text,
        )
        if subject and previous == subject[0]:
            text = text[len(subject[0]) :]
        previous = subject[0] if subject else None
        phrases[k] = text
    return phrases


def place(template, fact, valid):
    if not isinstance(template, str) or template.count(MARK) != int(bool(fact)):
        return ""
    line = template.replace(MARK, fact).strip()
    if not valid(line) or re.search(r"[◆#<>【】]|第[0-9]+镜", line):
        return ""
    return line


def weave(agent, task, lines, valid):
    keys = task["镜号"]
    core = bases(task)
    if any(len(t) > 41 for t in core.values()):
        return None
    cfg = task["口播预算"]
    drafts = {k: [] for k in keys}
    data = {
        "原问题": task["提问"],
        "藏品": task["对象"],
        "每镜固定事实": core,
        "故事设计": task["故事设计"],
        STYLE_REFERENCE: style_notes(task),
        "末段回应分工": task.get("末段回应分工", {}),
        "只供参考的节奏": {k: len(v) for k, v in zip(keys, lines)},
        "退回意见": task.get("修订线索", []),
        "每镜建议另写汉字数": {
            k: max(3, task.get("逐镜建议口播字数", {}).get(k, cfg["平均每镜口播字数"]) - units(f))
            for k, f in core.items()
        },
    }
    for turn in range(4):
        reply = agent.ask(
            "观看体验编剧",
            "写给一个站在展柜前的人，做一篇动人的非虚构声音散文。每个镜号的事实已经写好。"
            "只写听众的观看动作、联想、短问、过渡、感受，事实用一个◆代替，程序会把该镜事实逐字放回。"
            "有固定事实的镜号一定要写且只写一个◆，不可复述事实。◆替代的是完整陈述，末尾要另加标点。"
            "没有事实的首镜只从原问题写一句带悬念的问句，其他空位只写观察体验，不带◆。"
            "把◆放在句首、句中或句尾交替使用。少用问号，不要连续要求观众做动作。创作建议只作语气参考。"
            "想象自己在和朋友一同看展，写出呼吸、期待、迟疑、恍然大悟的变化，不要介绍写法。"
            "不准增加任何实物细节、部位、站坐姿、方向、材料、人物言行、场地、目的、发生过的事或历史推论。"
            "避免重复引导词。转入时代要点明身份；从背景转回实物要明确说回到眼前。"
            "末三镜合起来回答原问题。收尾句用主观感受解释开头的悬念，与首镜同一个形象相遇，不再问问题。"
            "按每镜建议另写汉字数写足，连事实含标点总长不超48字。只输出镜号为键、带占位符的完整台词为值的扁平JSON。",
            data,
            max(1850, len(keys) * 120),
            True,
        )
        if not isinstance(reply, dict):
            continue
        for k in keys:
            v = place(reply.get(k), core[k], valid)
            if v and v not in drafts[k]:
                drafts[k].append(v)
        missing = [k for k, v in drafts.items() if not v]
        if missing:
            data["修改要求"] = (
                "请补齐这些镜号："
                + ",".join(missing)
                + "，注意必须有一个◆且插入事实后不超48字。"
            )
            continue
        best = [
            min(opts, key=lambda v: abs(units(v) - cfg["平均每镜口播字数"]))
            for opts in drafts.values()
        ]
        if not pacing(best, task):
            return best
        n = sum(map(units, best))
        delta = cfg["目标口播字数"] - n
        data["修改要求"] = f"刚才合计{n}字。全片请写到{cfg['目标口播字数']}字。"
        data["每镜建议另写汉字数"] = {
            k: max(
                4,
                min(
                    40 - units(f), units(v) - units(f) + round(1.45 * delta / len(keys))
                ),
            )
            for (k, f), v in zip(core.items(), best)
        }
    if all(drafts.values()):
        return best
    return None
