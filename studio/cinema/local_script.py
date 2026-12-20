"""给小参数中文模型使用短回答格式。角色与场地由导演统一调度，独立审核保留。"""

import re
from difflib import SequenceMatcher
from .story import request, text, META, parse_act, factual_frame, letter_conflicts
from ..audio import normalize


def say(s):
    if isinstance(s, dict):
        s = s.get("say", s.get("text", ""))
    if isinstance(s, list) and s:
        s = s[-1]
    s = re.sub(r"[（(【][^）)】]*[）)】]", "", text(s, 80))
    s = re.sub("^.{1,8}[：:]", "", s)
    return normalize(s.strip('“” \\"‘’「」')).translate(str.maketrans(".,?!", "。，？！"))


def plausible(s):
    return (
        4 <= len(re.findall("[一-鿿]", s)) <= 26
        and not META.search(s)
        and not re.search(r"[a-zA-Z]|^(角色|他缓缓|她看着|只见|目光|画外|台词|演员|第.幕|他看向)", s)
    )


def verify_flags(a, body, res):
    """小模型会把原话直接抄进修改建议。缺少论证的意见交叉核实，保留初审原文。"""
    if not res.get("issues"):
        return res
    vague = []
    explicit = []
    rows = {r[0]: r for r in body["镜头"]}
    for item in res["issues"]:
        if (
            not isinstance(item, dict)
            or not str(item.get("index", "")).isdigit()
            or int(item["index"]) not in rows
        ):
            raise ValueError("史实审校的镜号不在本轮范围内")
        reason = text(item.get("reason"))
        if len(reason) < 10 or reason in ("台词与史实冲突", "史实冲突", "无依据的断言"):
            vague.append(int(item["index"]))
        else:
            explicit.append(item)
    if not vague:
        return res
    a.log("review", f"对 {len(set(vague))} 镜缺少具体理由的审校意见进行交叉复核")
    disputed = [rows[i] for i in dict.fromkeys(vague)]
    for b in range(0, len(disputed), 7):
        part = disputed[b : b + 7]
        allowed = {r[0] for r in part}

        def parse(x):
            found = x.get("conflicts")
            if not isinstance(found, list):
                raise ValueError("必须列出 conflicts 数组，无冲突时返回空数组")
            for i in found:
                if not isinstance(i, dict) or int(i["index"]) not in allowed or len(text(i["reason"])) < 8:
                    raise ValueError("请写原镜号和具体矛盾原因，不能只写“史实冲突”")
            return found

        explicit.extend(
            request(
                a,
                "证据复判员",
                "只找具体事实错误。先逐句检查是否属于说话人个人的担忧、愿望、问候、假设。"
                "这些属于剧情演绎，不要求出现在史料里。若把无证据的结果、年代、身份、重逢、回信或相反的寄送方向说成已发生，必须标记。"
                '旁白均须有证据。检查构图与道具是否违反时代规则。没有事实错误只输出 {"conflicts":[]}；'
                '确有错误则给出 {"conflicts":[{"index":原镜号,"reason":"明确写出原话和与之冲突的证据或限定","line":"修正后能直接说的台词"}]}。',
                dict(
                    依据=body["证据"],
                    限定=body["边界"],
                    片段=[dict(镜号=r[0], 类型=r[1], 台词=r[4], 场面=r[6] + r[7]) for r in part],
                ),
                860,
                parse,
            )
        )
    # 区分复核给出的创作说明和事实错误。保留所有说明，后续独立的题材规则仍会检查每一行。
    notes = []
    issues = []
    for item in explicit:
        row = rows[int(item["index"])]
        reason = item["reason"]
        personal = bool(re.search("保重|愿你|希望|若能|盼着|想念|好不好|还好吗|莫担心", row[4]))
        if (
            row[1] == "演绎"
            and personal
            and "剧情演绎而非事实" in reason
            and not re.search("史实冲突|矛盾|错误|不符|违背|无证据推断|回信|年代|道具|画面", reason)
        ):
            notes.append(item)
        else:
            issues.append(item)
    return dict(issues=issues, initial=res["issues"], rechecked=sorted(set(vague)), notes=notes)


def players(tr, no):
    if tr.get("groups"):
        return tr["groups"][no]
    names = list(tr["cast"])
    order = tr["acts"][no]
    mentioned = sorted([k for k in names if k in order], key=order.find)
    if len(mentioned) >= 2:
        return mentioned[:2]
    if len(names) >= 4 and no % 2:
        pref = names[2:]
    else:
        pref = names
    return list(dict.fromkeys(mentioned + pref + names))[:2]


def act(a, tr, p, shots, no, count, ctx):
    actors = players(tr, no)
    total = count - (no == 3)
    who = [actors[k % 2] for k in range(total)]
    facts = {r["id"]: r["claim"] for r in p["approved"]}
    topic = tr["acts"][no]
    place = ""
    if tr.get("groups"):
        place = "秦军营地" if "黑夫" in actors else "家中院落"
        topic = place + "，只有" + "和".join(actors) + "在场。亲人远在别处。" + topic
    incoming = [z["lines"][0]["text"] for z in shots if z["lines"]]

    def usable(words, speaker):
        if not plausible(words):
            return False
        if p["case"] != "letters":
            return True
        return not letter_conflicts(
            [dict(actor=speaker, lines=[dict(text=words)], frame="", action="")], set()
        )

    info = dict(
        问题=ctx["题目"],
        戏剧目的=topic,
        片名=tr["title"],
        设定=tr["world"],
        人物={k: tr["cast"][k]["want"] for k in actors},
        发言顺序=[name + "对" + actors[1 - actors.index(name)] + "说" for name in who]
        if tr.get("groups")
        else who,
        需要句数=total,
        证据=facts,
        上幕最后两句=incoming[-2:],
        禁用=p["limits"],
    )

    def parse(x):
        raw = x.get("lines") or x.get("dialogue")
        if not isinstance(raw, list) or not raw:
            raise ValueError(f"请给出 {total} 条对白的字符串数组")
        extracted = [say(v) for v in raw[:total]]
        if len(extracted) < total:
            a.log("write", f"第 {no + 1} 幕缺少 {total - len(extracted)} 句，按角色接续补写")
            extracted += [""] * (total - len(extracted))
        return extracted

    lines = request(
        a,
        "电影对白编剧",
        "只写两个人物的口语对白，一人说一句，必须真正在跟对方说话，不能写动作、旁白、解释。"
        "按发言顺序一共写指定条数，每条十至十八个汉字，后一人接着前一人的话说。"
        '每句表达不同意思、推动情节，不要重复、不要解释来源。直接返回 {"lines":["第一句","第二句"]}，只要台词正文，勿带人名、序号和说明。',
        info,
        300 + total * 75,
        parse,
    )

    def fresh(s, j):
        clean = lambda t: re.sub("[^一-鿿]", "", t)
        return usable(s, who[j]) and not any(
            SequenceMatcher(None, clean(s), clean(t)).ratio() >= 0.91 for t in incoming + lines[:j]
        )

    for j, words in enumerate(lines):
        if fresh(words, j):
            continue

        def replace(x):
            choices = x.get("variants") or x.get("lines") or [x.get("say")]
            for v in choices if isinstance(choices, list) else [choices]:
                if fresh(say(v), j):
                    return say(v)
            raise ValueError("三句都换成此前没说过的话，从一个新动作或顾虑入手")

        recipient = actors[1 - actors.index(who[j])]
        role = "只写说话人本人的第一人称对白。"
        if tr.get("groups") and who[j] in ("母亲", "母", "阿母"):
            role += "你现在就是一位牵挂远方儿子的母亲。你对身边的大儿子衷说话，自称我，称对方为你或孩子。写你想让他做的事，绝不能管他叫母亲或娘。"
        elif tr.get("groups") and who[j] in ("衷", "兄长衷"):
            role += "你是家中的长子，刚读完远在军中的两个弟弟的家信。请对身边的母亲说一句具体的安慰。别虚构家人团圆或回信。"
        elif tr.get("groups"):
            role += "你和兄弟在军中商量家书如何措辞。只针对眼前这件事说一个具体请求，只有兄弟能听见，家人不在身边。"
        lines[j] = request(
            a,
            "对白编辑",
            role
            + '写三句用词不同的备选，避免反复问候。每条十至十八个汉字，不能复述前文、补充历史事实、标注角色或写动作。只输出 {"variants":["直接说","犹豫着说","轻声请求"]}。',
            dict(
                扮演=who[j],
                正在和谁说话=recipient,
                角色情绪与目标=tr["cast"][who[j]]["want"],
                目的=topic,
                对方刚说=lines[j - 1] if j else "",
                已经谈过的主题=tr["theme"] if tr.get("theme") else "",
                这句的任务=[
                    "从眼前的物品说起",
                    "回应对方的担心",
                    "提出具体请求",
                    "压住情绪回答",
                    "促使对方做个决定",
                ][j % 5],
            ),
            250,
            replace,
        )

    def parse_notes(x):
        if not text(x.get("place")):
            raise ValueError("缺少具体的场地")
        if not isinstance(x.get("notes"), list) or len(x["notes"]) < total:
            raise ValueError("请为每句话都写一条表演指令")
        for m in x["notes"][:total]:
            if isinstance(m, list):
                m = dict(zip(("look", "move", "finish", "tone"), m))
            if (
                not isinstance(m, dict)
                or sum(len(text(m.get(k))) >= 4 for k in ("look", "move", "finish", "tone")) < 3
            ):
                raise ValueError(
                    "每句 notes 必须是一个包含眼神 look、动作 move、收尾 finish 和语气 tone 的对象"
                )
        return x

    details = request(
        a,
        "表演导演",
        "为每句对白设计不同的具体表演。仅使用提供的场地和角色。"
        '只输出 {"place":"场所与时间","light":"侧光颜色、场地细节","sound":"环境声","ids":["两三个真实的资料编号"],'
        '"notes":[{"look":"眼神落点和表情","move":"手部或身体的连续动作","finish":"末尾眼神与神态变化","tone":"情绪和重读、语速提示"}]}。'
        "notes 数量等于台词数，按顺序逐条填写。",
        dict(台词=list(zip(who, lines)), 本幕=topic, 时间背景=tr["world"], 证据=facts, 句数=total),
        380 + total * 168,
        parse_notes,
    )
    ids = list(dict.fromkeys(z for z in re.findall("[A-Z]+[0-9]+", str(details.get("ids"))) if z in facts))
    if not ids:
        # 为缺失编号的演绎场景选取文字重合最多的候选，由全片审核再判。
        ids = sorted(facts, key=lambda k: -len(set(facts[k]) & set(topic + "".join(lines))))[:2]
    rows = []
    for j, (role, words) in enumerate(zip(who, lines)):
        m = details["notes"][j]
        if isinstance(m, list):
            m = dict(zip(("look", "move", "finish", "tone"), m))
        if isinstance(m, str):
            m = dict(move=m)
        if not isinstance(m, dict):
            m = {}
        side = "右" if role == actors[0] else "左"
        question = "？" in words
        motion = text(m.get("move"), 70)
        tone = text(m.get("tone"), 58)
        start = text(m.get("look"), 66)
        finish = text(m.get("finish"), 62)
        if len(start) < 5:
            start = "循声望向画" + side + "的对方，眉心慢慢收紧"
        if len(motion) < 5:
            motion = "肩膀前倾，手指一紧又松开" if question else "收住呼吸，手从身前缓慢放下"
        if len(finish) < 5:
            finish = "微微扬眉，目光停在对方脸上" if question else "缓缓垂眼，嘴角动了一下又合上"
        if len(tone) < 4:
            tone = "急着开口，尾字上扬" if question else "轻声，后半句稍放慢，尾音收住"
        lab = re.split("[，。！？…、]", words)[0][:9] or role
        rows.append(
            dict(
                who=role,
                say=words,
                ids=ids,
                label=lab,
                place=place or details["place"],
                emotion=tone[:26],
                camera=("平视近景，略向前推", "反打，静止中近景", "从肩部缓慢靠近脸部", "眼部特写后停住")[
                    j % 4
                ],
                sound=text(details.get("sound")) or "环境微风，近处衣料摩擦声",
                tone=tone,
                frame="单人近景，微侧面朝画" + side + "。" + text(details.get("light"), 54),
                eyes=start,
                move=motion,
                end=finish,
            )
        )
    if no == 3:
        selected = [r for r in p["approved"] if r["kind"] in ("本体", "情境")]
        f = next((r for r in selected if len(r["claim"]) < 25), selected[0])
        words = f["claim"].rstrip("。") + "。"
        if len(words) > 26:

            def summarize(x):
                s = say(x.get("say"))
                if not 6 <= len(s) <= 26:
                    raise ValueError("只写十八个字，不能增加新事实。")
                return s

            words = request(
                a,
                "片尾旁白",
                '只用已核准的这一条事实，改写为十五到二十个汉字的短句。写成 {"say":"旁白"}。',
                {"已核准": words},
                160,
                summarize,
            )
        rows.append(
            dict(
                who="旁白",
                say=words,
                ids=[f["id"]],
                label="回到物证",
                emotion="平稳收束",
                tone="清楚缓慢",
                camera="静止空镜",
                place="空厅",
                frame="环境空镜",
                eyes="光线渐亮",
                move="窗影移动",
                end="缓慢淡出",
                sound="微风",
            )
        )
    seq = parse_act({"shots": rows}, count, tr, facts, shots)
    if no == 3:
        factual_frame(seq[-1], p)
    return seq
