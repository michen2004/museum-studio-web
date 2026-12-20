"""把完整的对手戏交给四幕表演导演，同场人物共享一份左右位置约定。"""

import re

from ..draftchecks import spoken_text
from ..settings import save
from .story import line_key, repeated


def line_table(data, tr, lengths, facts):
    cast = set(tr["cast"])
    acts = data.get("acts")
    if not isinstance(acts, list) or len(acts) != 4:
        raise ValueError("必须按顺序给出四幕对白")
    normalized = []
    seen = []
    for no, rows in enumerate(acts):
        count = lengths[no]
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError(f"第{no + 1}幕需要{count}镜")
        group = set(tr["groups"][no]) if tr.get("groups") else cast
        actors = set()
        unit = []
        for i, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != 4:
                raise ValueError("每镜须有说话人、台词、潜台词与编号数组")
            who, line, subtext, ids = row
            end = (no, i) == (3, count - 1)
            if (end and who != "旁白") or (not end and who not in group):
                raise ValueError(
                    f"第{no + 1}幕第{i+1}句说话人「{who}」不在场，本句只能用{'旁白' if end else '、'.join(sorted(group))}。"
                )
            if not isinstance(subtext, str) or not subtext.strip():
                raise ValueError("缺一句能指导表演的内在意图")
            line = spoken_text(line.strip('“” 「」"'), who)
            n_han = len(re.findall(r"[\u4e00-\u9fff]", line))
            if not 4 <= n_han <= 26:
                raise ValueError(
                    f"第{no + 1}幕第{i + 1}镜「{line[:48]}」有{n_han}个汉字，请限定在四至二十六个汉字"
                )
            # 冒号可用于先总说后分说。转为口播停连，防止把另一位说话人混入本镜。
            if any(
                re.search(r"(?:^|[。；，！、？\s])"+re.escape(s) + r"\s*[:：]", line)
                for s in (*cast, "旁白", "音效", "镜头", "动作", "台词", "低声")
            ):
                raise ValueError(
                    f"第{no + 1}幕第{i + 1}镜一句话里不能夹带第二位说话人或舞台指令"
                )
            if re.search(r"[a-zA-Z（）【】()]", line):
                raise ValueError(
                    f"第{no + 1}幕第{i + 1}镜不可包含外文、括号、证据号或舞台指令"
                )
            line = re.sub(r"[：:]\s*", "，", line)
            if repeated(line, seen):
                raise ValueError("请换掉原样复述的这句台词 " + line)
            seen.append(line_key(line))
            if who in cast:
                actors.add(who)
            if (
                not isinstance(ids, list)
                or not set(ids) <= set(facts)
                or (end and not ids)
            ):
                raise ValueError("末句要有明确依据，不能有未授权编号")
            unit.append({"who": who, "say": line, "play": subtext[:78], "ids": ids})
        if len(actors) < 2:
            raise ValueError(f"第{no + 1}幕只有一人说话")
        if not any(x["ids"] for x in unit):
            raise ValueError(
                f"第{no + 1}幕没有挂接物证，请重写一处与直接依据相关的对白并正确标注编号"
            )
        normalized.append(unit)
    return normalized


def dialogue_pass(a, context, tr, total, facts, folder):
    """纯文学工作稿，不把脚本中的主张写回史料。"""
    from .story import request

    counts = [round(total * (i + 1) / 4) - round(total * i / 4) for i in range(4)]
    task = dict(context, 角色动机和结构=tr, 各幕句数=counts)
    if tr.get("groups"):
        task["每幕在场人物"]=dict(enumerate(tr["groups"],1))
    score = request(
        a,
        "全片对白编剧",
        "只写完整四幕可演的对手戏。先把对白当广播剧通读一次，随后再交给摄影。"
        "人物有不同的习惯用词和说话节奏；有人遮掩，有人看破却不直说。"
        "第一句直接找对方要一个回应，令观众好奇他为什么不愿意答。正在做的事留给画面。"
        "默片能看明白的动作不要让人念出来。删去念手、指尖、眼神和道具位置的对白，换成角色不肯承认或想试探的事。"
        "道具只在它改变两人关系时说出口。不要把大纲里的镜头说明照抄成台词。"
        "每幕最后一句改变下一幕观众想知道的事。末幕要解决一个人对另一个人的误会或顾虑；史料没有说出的结局仍然留白。"
        "换人开口回应对方此刻的情绪。不同意、回避、打断、反问都可以，不要逐句互相下指令，禁止上句尾词当下句开头的机械顶真。"
        "让最难说的话到第三幕才说出来。结尾克制，用变化过的开场意象代替总结。"
        "不让人物彼此背诵常识。每组条件只完整说清一次。不重复解释题目，不把本来知道的事假装忘了。"
        "不要用‘先……再……’排队安排事务，不为拖时长反复说等等、看看、没事、问清。"
        "严格遵守每幕在场人物；被提及、想念、引用的人不等于出场，不能由他们开口。每人只说知道的事。没有同场的人不能面对面反应。"
        "演员台词大多十至十八字，长短交错，情绪由具体词和动作带出，不写现代术语或舞台说明。每句限定四至二十六个汉字。"
        "前三幕不设旁白，最后一幕最后一句才用有据旁白指明文物和回答。演员不要念文物编号或旁白。"
        "每幕至少一人提到一项有直接依据的事实并标注对应编号。纯情绪可留空依据，涉及事实要附必要编号。不得编出信件送达、交易结果、具体身世或英雄事迹当史实。"
        '输出 {"acts":[[["说话人","台词","想从对方那里得到什么或为什么克制",["证据号"]]],[],[],[]]}。按给定句数逐幕写满。',
        task,
        min(7200, total * 153 + 500),
        lambda result: line_table(result, tr, counts, facts),
    )
    from .drama import critique, workprint

    first = workprint(score)
    save(folder / "dialogue-draft.json", {"acts": score, "review": first})
    if first["pairs"] or first["concentration"] or first["acting"]["needs_edit"]:
        from copy import deepcopy

        old = [r for act in score for r in act]

        def revise(result):
            tape = deepcopy(old)
            changes = result["changes"]
            if not isinstance(changes, list):
                raise ValueError("需要返回修改行列表")
            used = set()
            for change in changes:
                n, line, intent, ids = change
                if type(n) is not int or n in used or n < 1 or n > len(tape):
                    raise ValueError("行号必须存在且只能改一次")
                used.add(n)
                tape[n - 1].update(say=line, play=intent, ids=ids)
            rows = []
            for i, count in enumerate(counts):
                offset = sum(counts[:i])
                rows.append(
                    [
                        [r["who"], r["say"], r["play"], r["ids"]]
                        for r in tape[offset : offset + count]
                    ]
                )
            fresh = line_table({"acts": rows}, tr, counts, facts)
            final_ids = {k for act in fresh for row in act for k in row["ids"]}
            if {k for r in old for k in r["ids"]} - final_ids:
                raise ValueError("不能删去全剧唯一出现过的证据。")
            return fresh

        def rewrite():
            return request(
                a,
                "对白文学主编",
                "读完一部四幕戏的台词再改。重点在于让人物像真实家人或同伴一样说话，能听懂对方没有说出的顾虑。"
                "相似镜号、同证据密集出现是排查线索，逐句判断是推进还是空转。将反复讲答案的地方改成一个人意识到代价后的具体回应。"
                "acting里的stage_lines可能在说画面可见的动作，dense指相邻多句像在念舞台说明，motifs指多次念出的同一种身体部位。"
                "对疑点逐项做默片测试。关掉声音也能看明白的事，把它转交给表演。让嘴里说的另有所指，给听众多一层发现。"
                "必要的前后呼应可以保留，但后一次要使听众重新理解第一次。结尾必须比开头多一件已经说开的心事。"
                "保留一次完整事实说明，其他镜可以补必要前提、承接上一动作或用生活细节表现情感。"
                "逐人连读每次主张。若刚说要等、要选甲，后面又主动去做乙，先交代触发这一转变的条件、他人反应或顾虑。"
                "担心别人劳累与决定立即行动是两件事。条件尚未满足时，把主动帮忙写成有前提的提议，不能直接宣布已经执行。"
                "不要把人物写成展签讲解员、对方说完又去复述。删除提示语和多余称谓。至少有一处欲言又止，一处想替对方分担却笨拙地掩饰。"
                "形象要来自本片，禁止套用套路。人名、处境、事实关系和屏幕动作不变。不得让虚构角色肯定未知结果或虚构原文。"
                "每幕仍须至少一条有确切编号的陈述。纯情绪留空依据。保持最后一句旁白点出核心物证，"
                "这句若已点明条件的结果，前面人物不许一再背诵条件。别用任何现代工作术语。"
                '输出 {"changes":[[全片行号,"新台词","真正想说的意思",["编号"]]]}。行号从1起，改动只覆盖有必要的行，每句四至二十六个汉字。',
                dict(task, 行号与定稿前台词=list(enumerate(old, 1)), 重复疑点=first),
                3700,
                revise,
            )

        from ..connect import DeepSeekFailure, ModelError

        try:
            improve = rewrite()
        except DeepSeekFailure:
            raise
        except ModelError as exc:
            if not str(exc).startswith("对白文学主编未通过结构检查。"):
                raise
            # 可选润色不合格式时，不让其部分结果污染剧本。仍须完成统稿、完整史审及盲读。
            a.log(
                "write",
                "润色没有交付完整合规的稿件，保留结构有效的原稿，交全稿统筹复查",
            )
            save(
                folder / "dialogue-edit.json",
                {"used": False, "reason": "润色稿格式无效", "review": first},
            )
            save(folder / "dialogue.json", score)
            return score
        after = workprint(improve)
        # 同样的证据和对白角色约束下，避免将反复报事实的一稿换成复述更重的一稿。
        if critique(after) <= critique(first):
            score = improve
        save(
            folder / "dialogue-edit.json",
            {"acts": improve, "review": after, "used": score is improve},
        )
    save(folder / "dialogue.json", score)
    return score


def axis_map(dialogue):
    """优先保持反打的成对方向。第三位人物同场时不假设全部为对视。"""
    pairs = {}
    for act in dialogue:
        cast = list(dict.fromkeys(x["who"] for x in act if x["who"] != "旁白"))
        if len(cast) == 2:
            first, last = cast
            if first not in pairs:
                pairs[first] = 1 - pairs.get(last, 1)
            if last not in pairs:
                pairs[last] = 1 - pairs[first]
    return pairs


def align(shots, sides):
    """只规范单人反打的画面侧与初始视向。道具、手、灯光、身体转折与动作轨迹不得改动。"""
    for shot in shots:
        who = shot.get("actor")
        if not who or who not in sides or shot.get("plate") or shot.get("key_action"):
            continue
        side = "左右"[sides[who]]
        gaze = "右左"[sides[who]]
        frame = shot["frame"]
        position = re.compile(
            r"("
            + re.escape(who)
            + r"(?:位于|在|居|站在)(?:画面?|屏幕))([左右])(?=侧|方|边|[，。；]|$)"
        )
        face = re.compile(
            r"((?:视线|目光|眼神|看|侧|面)(?:转)?[朝向](?:画框?|屏幕)?)([左右])(?=侧画外|方画外|画外|[，。；]|$)"
        )
        if not position.search(frame):
            frame = f"{who}位于画面{side}侧，" + frame
        shot["frame"] = face.sub(r"\1" + gaze, position.sub(r"\1" + side, frame))
        shot["axis"] = {"screen": side, "partner": gaze}
