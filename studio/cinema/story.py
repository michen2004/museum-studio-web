"""先写导演阐述、人物小传和四幕弧线，再带着前文逐幕生成表演指令。"""

from __future__ import annotations
import re, math
from ..connect import ModelError
from ..narrative import writing_context
from ..settings import Blocked, save, load
from ..audio import normalize

META = re.compile(
    "这件文物|该文物|出土|(?:黑夫|惊)家书|未载|未记载|史料|据记载|博物馆藏|剧情演绎|旁白|镜头|画面|无台词|本文|题名|考古学|屏幕|字幕|[【（）】]"
)


def text(v, n=100):
    return re.sub(r"[\r\n\t]+", " ", v).strip()[:n] if isinstance(v, str) else ""


def line_key(words):
    return re.sub(r"[^\w]|_", "", normalize(words)).casefold()


def repeated(words, seen):
    """允许短台词在远处呼应一次，不将标点变化当新台词。"""
    key = line_key(words)
    return bool(key and key in seen and (key == seen[-1] or len(key) > 14 or seen.count(key) >= 2))


def continuity_notes(shots):
    """保留上幕实际接点与每位出镜者最后状态，空镜的画外声不改变角色位置。"""
    if not shots:
        return {}
    last = {}
    for index, shot in enumerate(shots, 1):
        state = {
            "镜号": index,
            "地点": shot["motif"],
            "动作": shot["beats"][1],
            "结束位置与视线": shot["beats"][-1],
            "情绪": shot["emotion"],
            "景别运镜": shot["camera"],
        }
        if shot.get("actor"):
            last[shot["actor"]] = state
    return {
        "上幕切出": {**state, "声响": shot["sound"], "说话": shot["lines"]},
        "各人物最近出镜": last,
    }


def approved_facts(pack):
    scope = pack.get("scope", {}).get("ids")
    return {
        f["id"]: f["claim"]
        for f in pack["approved"]
        if scope is None or f["id"] in scope
    }


def request(a, role, spec, data, cap, parse):
    problem = ""
    for trial in range(5 if role == "本幕编剧与表演导演" else 3):
        try:
            ans = a.ask(
                role, spec, dict(data, 修正要求=problem, 重写轮次=trial + 1) if problem else data, cap, True
            )
            return parse(ans)
        except (AttributeError, TypeError, KeyError, ValueError, IndexError, ModelError) as e:
            problem = (str(e) if isinstance(e, ValueError) else "请严格按给出的 JSON 格式完整作答")[:110]
            a.log("write", f"{role} 第 {trial + 1} 轮格式检查未通过 · {problem}")
    raise ModelError(role + "未通过结构检查。" + problem)


def treatment(x):
    roles = {}
    used = set()
    for r in x["cast"][:4]:
        k = text(r.get("name"), 8)
        if not k or k in ("空镜", "旁白") or k in roles:
            continue
        woman = "女" in str(r.get("sex", ""))
        # 男、女各有多种音色。整个项目内固定角色与声线的对应关系。
        choices = (
            ["Serena", "Vivian", "Sohee", "Ono_Anna"] if woman else ["Ryan", "Uncle_Fu", "Dylan", "Aiden"]
        )
        if re.search("老|五十|六十|父|伯|长者", str(r)) and not woman:
            choices[0], choices[1] = choices[1], choices[0]
        v = next(z for z in choices if z not in used)
        used.add(v)
        roles[k] = dict(
            voice=v,
            sex="女" if woman else "男",
            look=text(r["look"], 155),
            voice_note=text(r["voice"], 78),
            want=text(r["want"], 86),
        )
    acts = [
        text(
            (z.get("description") or z.get("outline") or z.get("content") or z.get("情节"))
            if isinstance(z, dict)
            else z,
            190,
        )
        for z in x["acts"]
    ]
    if (
        not 2 <= len(roles) <= 4
        or len(acts) != 4
        or not all(acts)
        or any(len(r["look"]) < 6 or not r["voice_note"] for r in roles.values())
    ):
        raise ValueError("请写两至四个角色，四个非空幕纲，每位角色写清外观和声音。")
    title = text(x["title"], 16).strip("《》")
    if not title or not text(x["world"]):
        raise ValueError("缺少片名或时代场景")
    return dict(
        title=title,
        cast=roles,
        acts=acts,
        world=text(x["world"], 140),
        method=text(x["method"], 200),
        followup=text(x.get("followup")),
        theme=text(x.get("theme")),
    )


def parse_act(x, count, tr, approved, history, *, check_staging=False):
    result = []
    seen = [line_key(z["lines"][0]["text"]) for z in history if z["lines"]]
    rows = x.get("shots", [])
    if len(rows) != count:
        raise ValueError(f"需要恰好 {count} 镜，刚才只返回 {len(rows)} 镜")
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("shots 内每一镜均须为对象")
        speaker = text(row.get("who"), 9).strip("「」“”")
        if speaker not in tr["cast"] and speaker not in ["空镜", "旁白"]:
            raise ValueError("说话人须严格选用 " + ",".join(tr["cast"]) + " 或空镜、旁白")
        kind = "史实" if speaker == "旁白" else "演绎"
        ids = list(dict.fromkeys(re.findall("[A-Za-z]+[0-9]+", str(row.get("ids", "")))))
        if any(k not in approved for k in ids):
            raise ValueError(f"本幕第{index}镜引用了题目范围以外的编号，请只引用当次核准的事实。")
        if not ids and speaker == "旁白":
            raise ValueError("旁白必须写已核准的资料编号")
        actor = speaker in tr["cast"]
        raw = text(row.get("say"), 100).strip('“”「」" ')
        words = normalize(re.sub(r"^" + re.escape(speaker) + r"\s*[：:]\s*", "", raw)) if speaker != "空镜" else ""
        if speaker != "空镜":
            n = len(re.findall(r"[\u4e00-\u9fff]", words))
            if not 4 <= n <= 26 or re.search(r"[a-zA-Z（）()【】]", words):
                raise ValueError("每个非空镜的 say 只含四至二十六个中文汉字与标点。不要括号、动作或编号。")
            if actor and META.search(words):
                raise ValueError("不要让剧中人朗读考据或舞台说明")
            if repeated(words, seen):
                raise ValueError("换句话说，不要重复这句 " + words)
            seen.append(line_key(words))
        parts = [text(row.get(k), 85) for k in ("eyes", "move", "end")]
        if any(len(z) < 3 for z in parts) or not text(row.get("place")) or not text(row.get("frame")):
            raise ValueError("每行完整填写 place、frame、eyes、move、end，空镜也要写三段运动。")
        if not text(row.get("tone")):
            raise ValueError("需要填写完整的语气或空镜氛围")
        if not all(text(row.get(k)) for k in ("camera", "emotion", "sound")):
            raise ValueError(f"本幕第{index}镜缺少具体运镜、情绪或环境声。")
        # 整幕创作可按本次问题重新调度。旧版本地脚本为逐句生成，音色与机位独立校验。
        if actor and check_staging:
            current = tuple(line_key(p) for p in parts)
            if not all(current) or len(set(current)) < 3:
                raise ValueError(f"本幕第{index}镜需分开写起始视线、实际动作和收尾变化。")
            if any(
                prev.get("actor") == speaker and current == tuple(line_key(p) for p in prev.get("beats", ()))
                for prev in history + result
            ):
                raise ValueError(f"本幕第{index}镜照搬了{speaker}之前的三段表演。请接着上个动作写出变化。")
        duration = 5.2 if not words else max(5.9, min(9.6, 3 + len(words) * 0.249))
        result.append(
            dict(
                label=text(row["label"], 15),
                motif=text(row["place"], 30),
                actor=speaker if actor else "",
                camera=text(row["camera"], 70),
                sound=text(row["sound"], 68),
                frame=text(row["frame"], 115),
                beats=parts,
                action="。".join(z.rstrip("。") for z in parts) + "。",
                emotion=text(row["emotion"], 48),
                kind=kind,
                evidence=ids,
                visual="h3",
                seconds=duration,
                lines=[dict(speaker=speaker, text=words, tone=text(row["tone"], 80))] if words else [],
            )
        )
    if sum(bool(s["actor"]) for s in result) < math.ceil(count * 0.6):
        raise ValueError("至少六成镜头必须是真正的人物对话，不能用旁白或空镜代替")
    if not any(z["evidence"] for z in result):
        raise ValueError("本幕至少有一镜引用已核准的证据编号")
    if len(set(z["actor"] for z in result if z["actor"])) < 2:
        raise ValueError("本幕需要两个不同角色相互回应")
    if check_staging:
        from .grips import validate
        validate(history,result)
    return result


def write(b, p, d, a, folder):
    if a.current == "library":
        raise Blocked("微电影需要能写全新剧本的实时文字模型。")
    if not any(x["kind"] in ("本体", "情境") for x in p["approved"]):
        raise Blocked("只有照片观察或类比资料，无法拍摄有史实根据的故事。请补充本件馆藏资料。")
    # 仅传递切入角度与知识深度。原始画像以及本地推理的自由文本不传至云端。
    facts = approved_facts(p)
    if not any(f["id"] in facts and f["kind"] in ("本体", "情境") for f in p["approved"]):
        raise Blocked("当前题目范围没有可支撑微电影的本体或情境资料。")
    question = b.question or d.get("selected_topic",{}).get("question") or d.get("intent") or p["title"]
    context = dict(
        文物=p["title"],
        题目=question,
        主线=d["angle"],
        侧重=d["secondary"],
        深度=d["depth"],
        视觉切入=d["analogy"],
        边界=p["limits"],
        已核准=facts,
        时长=b.duration,
        **writing_context(d, question, facts),
    )
    if p["case"] == "letters":
        context["本件创作约束"] = (
            "先问母亲、再报自己平安。若涉及布价，只能按家乡布贱则家里做夏衣寄给军中兄弟、布贵则家里寄钱让兄弟当地置办的条件商量。"
            "谁都不知道实际布价，不能确定买了什么、寄了什么、收到了什么。既不寄钱回家，也不能把低价条件下改寄钱写成争执。"
            "冲突来自掩饰自己的困顿还是让家人看懂需要；表演用衣袖、提笔时的迟疑和未说出的担心承接，不凭空编出交易结果。"
            "两地相隔。营中只有黑夫、惊，家中只有兄长衷、母亲。只选军中两人，或四名角色都用。每幕严格只选一地，没有当面交信、团圆、写回信。四人束发。用毛笔在木牍上写信，绝不能刻字或用纸。家中读信反应属想象。每幕推进不同的选择，不重复争论布价。"
        )
    plate = p.get("artifact_ref")
    from . import tally

    if plate:
        if not {z[0] for z in tally.FACTS} <= set(facts):
            raise Blocked("国博资料未全部通过，无法保证验合情节。")
        tally.direction(context)

    def parse_treatment(x):
        tr = treatment(x)
        if plate:
            tally.fixed_cast(tr)
        return tr

    tr = request(
        a,
        "微电影导演",
        "每幕结束都要发生具体变化，使下一幕有继续的必要。先写各自想保护什么，再写两人为何不能同时如愿，"
        "第三幕让一人行动并付出代价，第四幕让结果和核准事实一起回应原问，不靠人物总结道理。"
        "创作建议只决定表达方式，不得覆盖史实、人物边界与关键物证动作。"
        """从文物中找一个有悬念的日常抉择，用人物的行动回答题目。按观众切入点选择细节和摄影方式，别提画像。写一个新故事，不照搬已有影片。让同一个动作或声音在结尾变义。选二到四位虚构的成年普通人，或有依据的非知名普通人，绝不描绘公众人物、知名历史人物、现有影视角色。服装、场所与年龄自洽，每幕至少两人对手戏，不编造真实人物事迹与结局。角色名字固定。每幕只写情节梗概。输出 {"title":"片名","theme":"冲突","world":"地点、时代、光线和服装的统一美术设定","method":"怎样用镜头讲清主线","followup":"余韵提问","cast":[{"name":"中文短名","sex":"男或女","look":"年龄写明成年、发型、脸型、固定服饰颜色与材质","voice":"音色年龄语速","want":"渴望和顾虑"}],"acts":["第一幕悬念","第二幕关系","第三幕抉择","第四幕回应"]}。""",
        context,
        1400,
        parse_treatment,
    )
    if p["case"] == "letters":
        tr["world"] = (
            "战国末年中国秦军与秦地民居，成年秦人束发髻、粗麻交领古装，毛笔写薄木牍。" + tr["world"]
        )
        for r in tr["cast"].values():
            r["look"] = re.sub("短发|寸头|平头", "头发在头顶束髻", r["look"])
        tr["acts"] = [re.sub("信纸|纸张|纸片|纸上", "木牍", z) for z in tr["acts"]]
        tr["method"] = re.sub("信纸|纸张|纸片|纸上", "木牍", tr["method"])
        tr["acts"] = [
            re.sub("将信折起|将木牍折起|折起信件|把信折好|折叠家书", "将木牍轻轻收好", z)
            for z in tr["acts"]
        ]
        separate_locations(tr, a)
    save(folder / "treatment.json", tr)
    d.update(method=tr["method"], followup=tr["followup"])
    shots = []
    total = round((b.duration - 4) / 7.25)
    dialogue=None
    if d.get("required") and not plate and a.current=="deepseek":
        from .dialogue import dialogue_pass,axis_map
        dialogue=dialogue_pass(a,context,tr,total,facts,folder)
        sides=axis_map(dialogue)
        context["反打约定"]={w:"画面"+"左右"[v]+"侧，对方在"+"右左"[v]+"方画外" for w,v in sides.items()}
    # 软时长轨道，依据对白的实际长度分配。片尾单独保留四秒。
    for no, act in enumerate(tr["acts"]):
        count = round(total * (no + 1) / 4) - len(shots)
        info = dict(
            context,
            人物与结构=tr,
            当前幕=no + 1,
            当前目的=act,
            镜数=count,
            已有对白=[[s["lines"][0]["speaker"], s["lines"][0]["text"]] for s in shots if s["lines"]],
            **continuity_notes(shots),
        )
        a.log("write", f"第 {no + 1} 幕 · {count} 镜 · {act[:65]}")
        if plate:
            seq = tally.make_act(a, tr, info, tally.schedule(total, no), facts, shots)
            shots += seq
            save(folder / f"act-{no + 1}.json", seq)
            continue
        if a.current == "local":
            from .local_script import act as write_local_act

            local_pack = {**p, "approved": [f for f in p["approved"] if f["id"] in facts]}
            seq = write_local_act(a, tr, local_pack, shots, no, count, context)
            shots += seq
            save(folder / f"act-{no + 1}.json", seq)
            continue
        spec = """你写一段可实际拍摄的中文电影。仅写当前幕，镜数严格等于输入。每镜约七秒，至少六成为两位以上角色的单人反打对白。一个镜头只让一个角色出镜，构图为正面或微侧近景，对方完全在画外，人物沿用名字。每个角色在同一场所与衣着内活动。一个问题接一个回应，说人话，有迟疑、打断、克制的情绪，别讲道理。每镜说一到三句，共八到二十个汉字，推动故事。起、转、收都要有具体的表演动作。可用一镜无人的环境或物件空镜作为转场。旁白只能用无人实景，内容只讲有依据的事实。最后一幕最后一镜用旁白点明文物和核心事实。全片会标注演绎，禁止杜撰考据，禁止呈现公众人物。至少一镜使用已核准的命题编号，虚构情境可留空。严格输出 {"shots":[{"label":"短镜名","place":"具体场地","who":"角色原名或空镜或旁白","say":"中文对白，空镜留空","ids":["相关命题编号"],"emotion":"情绪前后变化","tone":"具体哪里加快、重音或换气","frame":"首帧构图、光线及道具，不写多名人物","camera":"景别与运镜","eyes":"起始眼神落点和面部表情","move":"身体或手部连贯动作","end":"收尾眼神与表情变化","sound":"现场环境或拟音"}]}。注意只有最后一幕才写结尾。空镜的 eyes、move、end 填写光线与物件变化。说话人绝对不能朗读舞台提示和史料讲解。避免连续同一个人说话。"""

        spec += (
            "同一空间按上幕切出地点、角色末动作、身体朝向和手中物件接戏，换时空由声音或动作相似处搭桥。"
            "反打时两人看向相反的画外方向。读上幕末句，从回答、回避或动作中选一个接住，不能重置冲突。"
            "每镜只安排一个可完成的动作。先写目光落点，再写姿势或手势的变化，最后留下下镜能接的姿态。"
            "涉及物件的关键动作要让手、物件、终点同框可辨，绝不能切到表情替代动作。对白反打可在近景和中近景间变化。"
            "语气与本句具体词语相连，写明换气、重读或欲言又止之处。前后镜的情绪变化要有明确触发。"
            "只有核准事实可以写入旁白，终幕旁白必须明确引用最直接的编号，不要把所有编号都列上。"
        )

        if dialogue:
            from .acting import assign, join
            spec=assign(info,dialogue[no])

        def parse(x):
            if dialogue:
                x=join(x,dialogue[no],info["表演任务"])
            if no == 3 and x.get("shots") and x["shots"][-1].get("who") != "旁白":
                raise ValueError("终幕最后一镜须写旁白，引用直接支持题目答案的核准编号，不能让演员代为宣读。")
            if len(x.get("shots", [])) != count:
                raise ValueError(f"本幕必须恰好 {count} 镜。")
            if not dialogue:
                fix_lines(x, shots, tr, a, facts, act)
            seq = parse_act(x, count, tr, facts, shots, check_staging=True)
            if dialogue:
                from .dialogue import align
                from .coverage import arrange
                for s in seq:
                    s["act"]=no+1
                align(seq,sides)
                arrange(seq)
            for z in seq:
                if z["kind"] == "史实":
                    factual_frame(z, p)
            if no == 3 and seq[-1]["kind"] != "史实":
                raise ValueError("终幕末镜必须是有出处的旁白收尾")
            return seq

        shots += request(a, "分幕编剧与表演导演", spec, info, min(6000, 350 + count * 490), parse)
        save(folder / f"act-{no + 1}.json", shots[-count:])
    # 片尾不追加未经逐镜审查的历史判断。
    shots.append(
        dict(
            label="创作说明",
            visual="credit",
            actor="",
            kind="演绎",
            evidence=[],
            seconds=4,
            camera="静止片尾",
            frame="墨底与馆藏题名",
            motif="片尾",
            action="馆藏题名和创作说明淡入。",
            beats=["题名浮现。", "留出读字时间。", "弦音与字幕一同收住。"],
            lines=[],
            sound="只留弦音余响",
            emotion="安静收尾",
            caption=p["title"][:28],
        )
    )
    return tr["title"], shots, "原创微电影"


def separate_locations(tr, a):
    """特定藏品的通信双方不能相见。其余故事不强加地理或演员假设。"""
    soldiers = ["黑夫", "惊"]
    if not all(name in tr["cast"] for name in soldiers):
        return
    family = [k for k in tr["cast"] if k in ("衷", "兄长衷", "母亲", "母", "阿母")]
    groups = []
    for i, outline in enumerate(tr["acts"]):
        # 读信时引用的人名并不等于有人在场。先看场景头和表演主体，再参考叙述。
        stage = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", outline)
        lead = re.split(r"[：:。，、；]",stage,1)[0][:22]
        camp = bool(re.search("军中|营帐|军帐|营中|军营|帐中|营地",lead))
        home = bool(re.search("家中|乡间|村里|家里|家乡|家宅|母亲家",lead))
        if not (camp or home):
            actor = re.search(r"(黑夫|(?<![吃受震])惊(?![讶诧喜恐动])|母亲|兄长衷|衷|阿母)(?=在|用|看|写|读|拿|提|把|按|展开|抬|接|推|与|和|、|走|说|问|摸|站|停|坐)",stage)
            if actor:
                camp = actor[1] in soldiers
                home = not camp
            else:
                camp = bool(re.search("军中|营帐|军帐|营中|军营|营地|黑夫",stage))
                home = bool(re.search("家中|乡间|村里|家里|衷|母亲读|母亲接",stage))
        meeting = bool(
            re.search("递[给交].{0,6}母|交给母|相见|重逢|团圆|回信|母亲问.{0,16}(黑夫|惊)", stage)
        )
        group = family if len(family) == 2 and (meeting or home and not camp) else soldiers
        groups.append(group)
        if meeting or (home and len(family) < 2 and not camp):
            a.log("write", f"第 {i + 1} 幕修正通信地点，限制同场人物，避免虚构重逢或回信")
            here = "在军中商量怎么向家里开口" if group == soldiers else "在家里揣摩远方的两人想要表达什么"
            tr["acts"][i] = (
                "、".join(group)
                + here
                + "。"
                + ["提出最担心的事", "质疑上一幕的判断", "必须做一个选择", "以一个新动作回应开头"][i]
                + "。主线是"
                + tr["theme"]
            )
    tr["groups"] = groups


def factual_frame(s, p):
    """实证配音只配无人物的情境空镜，不把虚构行为当成实录。"""
    view = (
        "斜光中的木纹与毛笔笔毫，墨色渐深"
        if p["case"] == "letters"
        else "博物馆展厅远景，天光落在模糊的展柜边缘，不出现可辨认的物品和文字"
    )
    beats = ["冷色微光从暗处出现。", "光斑缓慢移过画面，焦点落向亮部。", "停在柔和的侧光里，为片尾留白。"]
    s.update(
        label="回到物证",
        actor="",
        motif="情境空镜",
        frame=view,
        beats=beats,
        action="".join(beats),
        camera="固定空镜，极慢推进",
        sound="风声渐远，弦音收住",
        emotion="从故事回到史实",
    )
    s["lines"][0].update(speaker="旁白", tone="清晰平稳，地名、人名念准，最后几个字慢下来")


def letter_conflicts(shots, changed):
    """把有明确物证边界的冲突交回编剧，并在下一轮再次检查。"""
    conflicts = []
    for i, s in enumerate(shots, 1):
        if changed and i not in changed:
            continue
        words = "".join(l["text"] for l in s["lines"])
        directions = s["frame"] + " " + s["action"]
        issues = []
        if s.get("actor") in ("母亲", "母", "阿母") and re.search(
            "^(?:母亲|娘|阿母)[，！。？、]|母莫忧|母亲身体可好", words
        ):
            issues.append("母亲不能对自己喊娘。让她以母亲口吻向家中人说话。")
        if s.get("actor") in ("黑夫", "惊") and re.search(
            "寄.{0,4}钱.{0,3}(?:回家|回去|给娘)|给(?:家里|娘)寄钱", words
        ):
            issues.append("寄钱方向颠倒。家人可能寄钱给在外服役的兄弟，不能说兄弟向家里寄钱。")
        if re.search(
            "信纸|纸张|纸上|纸片|信封|刻刀|刻字|钢笔|煤油灯|电灯|(?:信|木牍|牍片).{0,4}折[好起叠]|折[好起叠].{0,4}(?:信|木牍)",
            directions + words,
        ):
            issues.append("画面中的书写工具或照明穿越时代。用毛笔蘸墨写木牍，灯具留在画外。")
        if s.get("actor") in ("黑夫", "惊") and re.search(
            "(?:看向|望向|直视|盯着|递给|交给|抬眼看|转身看)(?:画外的?)?(?:母亲|娘|衷)", directions
        ):
            issues.append("动作把两地人物安排在一起，军中只能看向另一位士兵或木牍。")
        if re.search(
            "(?:写好|写了|收到|读完|拆开|寄出|捎来|念完|看见).{0,6}回信|(?:母亲|娘)的回信",
            directions + words,
        ):
            issues.append("画面或对白虚构了有实物依据的回信。去掉回信，只呈现写家书或想象家人读信。")
        if re.search(
            "布(?:价|料).{0,3}(?:已经|涨了|跌了|买好)|买好.{0,4}布|知道家乡布价贵", words
        ) and not re.search("万一|要是|若|假如|如果|怕.{0,6}布|吗|？", words):
            issues.append("不能断定实际布价、涨跌或买布结果。保留远在军中的不确定性。")
        if issues:
            conflicts.append(dict(index=i, reason="".join(issues), line=""))
    return conflicts


def revise(s, issue, p, a):
    facts = approved_facts(p)
    if not s["lines"]:
        raise Blocked("无对白镜头的事实争议需复核。" + str(issue.get("reason"))[:90])
    if p.get("artifact_ref"):
        from .tally import fact_guard

        def parse_line(x):
            v = normalize(text(x.get("say"), 80))
            fact_guard(v, "修订对白")
            if not 5 <= len(re.findall("[一-鿿]", v)) <= 24:
                raise ValueError("仅改写台词，每镜五至二十四字")
            if s.get("plate") == "reveal" and not all(k in v for k in ("阳陵虎符", "合", "调兵")):
                raise ValueError("收尾保留阳陵虎符与验合调兵")
            return v

        s["lines"][0]["text"] = request(
            a,
            "对白复核员",
            '仅改一句话，按证据修正问题，保留说话人、情绪和原动作，旁白须提阳陵虎符与验合调兵。输出 {"say":"五至二十四字"}',
            dict(依据=facts, 问题=issue, 镜头=s),
            440,
            parse_line,
        )
        return
    actor = bool(s.get("actor"))
    replacement = text(issue.get("line"), 70)
    original = re.sub("[^一-鿿]", "", s["lines"][0]["text"])
    if (
        actor
        and not META.search(replacement)
        and re.sub("[^一-鿿]", "", replacement) not in original
        and 4 <= len(re.findall("[一-鿿]", replacement)) <= 26
        and not re.search("画面|构图|持刀|动作|场景|容貌|身着|原件文字|原文", str(issue.get("reason", "")))
    ):
        s["lines"][0]["text"] = normalize(replacement)
        s["lines"][0]["retime"]=True
        return

    def parse(r):
        ids = list(dict.fromkeys(i for i in re.findall("[A-Z]+[0-9]+", str(r["ids"])) if i in facts))
        words = normalize(text(r["say"], 80)).strip("“” ")
        if issue.get("must_rewrite"):
            if line_key(words)==line_key(s["lines"][0]["text"]):
                raise ValueError("不能再次给出原先已退回的对白，请按原编号改写")
            if issue.get("anchor") not in ids:
                raise ValueError("必须保留引发退回的核准编号，修正原有关系")
        if actor and META.search(words):
            raise ValueError("这是剧中人要说的口语，不要让他说考据或画面说明。")
        if not ids or not 4 <= len(re.findall("[一-鿿]", words)) <= 26:
            raise ValueError("证据编号或字数错误")
        parts = [text(r[k], 80) for k in ("eyes", "move", "end")]
        if not all(parts) or not text(r["frame"]):
            raise ValueError("需要画面修正")
        return ids, words, parts, text(r["frame"], 120)

    who = (
        "你在给剧中的"
        + s["actor"]
        + "写台词，必须用第一人称、对话口吻，只说自己想说的话，拒绝念档案或提及后来的事。"
        if actor
        else "旁白只陈述一条可证事实，画面无人，无假想历史动作。"
    )
    r = request(
        a,
        "史实修订编剧",
        who
        + '请同时解决对白、构图、动作和引用的争议。删掉不能证实的描述。保留原人物与情感。输出 {"say":"八到二十个汉字","ids":["能直接支持的编号"],"frame":"修订画面","eyes":"起","move":"转","end":"收"}。',
        dict(证据=facts, 边界=p["limits"], 镜头=s, 问题=issue, 改写要求="保留本句对上下文的作用、物件与动作，禁止复述已退回的原话。"),
        620,
        parse,
    )
    ids, words, parts, frame = r
    s["lines"][0]["text"] = words
    s["lines"][0]["retime"]=True
    if s.get("act"):
        s["seconds"]=max(5.9, min(9.6, 3+len(words)*.249))
    s.update(evidence=ids, beats=parts, action="。".join(z.rstrip("。") for z in parts) + "。", frame=frame)
    if s["kind"] == "史实":
        factual_frame(s, p)


def fix_lines(x, shots, tr, a, facts, act):
    """只改写过短、过长、重复或把舞台提示念出来的句子。允许两地呼应一次。"""
    rows = x.get("shots", [])
    for j, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("每个镜头均须为对象")
        rows[j] = {k.strip(): v for k, v in r.items()}
    seen = [line_key(s["lines"][0]["text"]) for s in shots if s["lines"]]
    bad = []
    for j, r in enumerate(rows):
        if r.get("who") == "空镜":
            continue
        s = re.sub("（[^）]*）|【[^】]*】", "", text(r.get("say"))).strip("“” ")
        r["say"] = s
        n = len(re.findall("[一-鿿]", s))
        if (
            not 4 <= n <= 26
            or (r.get("who") != "旁白" and META.search(s))
            or repeated(s, seen)
            or re.match("^(镜头|笔尖|画面|目光|眼神|他缓缓|她缓缓)", s)
        ):
            bad.append(j + 1)
        if line_key(s):
            seen.append(line_key(s))
    if bad:
        output = a.ask(
            "台词修订员",
            '仅改指定行，必须是角色自己要说的话，紧接上句回应，不能讲解画面、写动作或重复已有台词。每行十至十八个中文汉字。旁白必须服从证据。输出 {"lines":[[镜号数字,"台词"]]}。',
            dict(
                人物=list(tr["cast"]),
                本幕=act,
                已核准=facts,
                待改行号=bad,
                台词=[[i + 1, r.get("who"), r.get("say")] for i, r in enumerate(rows)],
                前文末句=[s["lines"][0] for s in shots if s.get("lines")][-2:],
                禁止复读=[s["lines"][0]["text"] for s in shots if s.get("lines")],
                表演=[r.get("move") for r in rows],
            ),
            950,
            True,
        )
        for pair in output.get("lines", []):
            if isinstance(pair, list) and len(pair) >= 2 and str(pair[0]).isdigit():
                num, s = int(pair[0]), pair[-1]
                if num in bad and text(s):
                    rows[num - 1]["say"] = text(s)


def complete(plan, folder, b):
    tr = load(folder / "treatment.json")
    plan.update(
        cinema=True, cast=tr["cast"], world=tr["world"], theme=tr["theme"], provider=b.provider, version=2
    )
    body = plan["shots"][:-1]
    if any(s.get("coverage") for s in body):
        plan["version"]=3
    total = (b.duration - 4) * 24
    weights = [s["seconds"] for s in body]
    from .tally import lock

    for i, s in enumerate(body):
        start = round(total * sum(weights[:i]) / sum(weights))
        end = round(total * sum(weights[: i + 1]) / sum(weights))
        if s["lines"]:
            phrase = s["lines"][0]
            if len(phrase["text"]) > 38 or re.search("[()（）]", phrase["text"]):
                raise Blocked("复核后对白不适合直接配音。")
            if bool(s["actor"]) and phrase["speaker"] not in tr["cast"]:
                raise Blocked("角色不一致。")
        # 每镜以定妆照为锚点，避免补审退回的镜头污染后续镜头。
        s.update(start=start, end=end, frames=end - start, from_shot=0)
        if plan["version"]>=3:
            s["blocking_version"]=3
        s["lock"] = lock(s)
    plan["shots"][-1].update(start=total, end=total + 96, frames=96)
