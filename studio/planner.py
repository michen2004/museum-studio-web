"""在已通过的证据范围内写作。剪辑、时间轴与复核均在模型之外强制执行。"""

import math
import re

from . import relations
from .connect import Agents, ModelError
from .curated import beat, film, series
from .evidence import infer, retrieve, select_case, verify
from .identify import identify, require_reference
from .knowledge import KB, subjects, suggest
from .models import ShotText
from .research import research, should_research
from .settings import Blocked, load, save


def materials(b, folder, log, research_only=False):
    a = Agents(b.provider, log)
    image = folder / "input.jpg"
    info = None
    if b.recognize:
        if not image.is_file():
            raise Blocked("启用图片比对时请附图")
        info = identify(image.read_bytes(), b.cloud_identify)
        save(folder / "identification.json", info)
        log("identify", info["message"])
        matched = info["subject"]
        named = subjects(b.artifact or b.question) if b.case in ("auto", "custom") else [b.case]
        if matched and named and named != [matched]:
            raise Blocked("参考图与所选主题不一致，请核对照片和展签。")
        if not b.artifact and not named:
            if not matched:
                raise Blocked("照片未能确定检索对象，请填写文物名称并补充机构来源。")
            b = b.model_copy(update=dict(artifact=KB["cases"][matched]["title"], case="auto"))
    selected = select_case(b)
    if selected == "jar" and not image.is_file() and not research_only:
        require_reference("jar")
    if selected == "tally" and b.cinema:
        require_reference("tally")
    log("source", "比对馆藏、情境及来源的适用范围")
    if should_research(b):
        pack = research(b, a, folder, log)
        if image.exists():
            pack["limits"].append("上传照片未被鉴定为该藏品，不能证明实物身份。")
    else:
        pack = retrieve(b, image.exists(), a)
        log("source", f"知识库 {KB['version']} · 命中 {len(pack['knowledge']['ids'])} 条资料")
        save(folder / "candidates.json", pack)
        pack = verify(pack, a)
    if info:
        pack["identification"] = info
    save(folder / "dossier.json", pack)
    sources_doc(pack, folder)
    if not pack["approved"]:
        raise Blocked("没有已核准的命题。请提供展签名称、机构页面、原文和可核实的陈述。")
    log("source", f"通过 {len(pack['approved'])} 条，暂缓 {len(pack['held'])} 条")
    if research_only:
        return a, pack, None
    if getattr(b,"strict_gallery",False) and not pack["knowledge"].get("admission"):
        raise Blocked("严格模式需要公开馆藏检索和跨机构原文核验。")
    if pack["knowledge"].get("admission"):
        if getattr(b,"strict_gallery",False):
            from .corroborate import grade
            cross=pack["knowledge"]["admission"].get("cross",{})
            if not any(grade(cross.get(x["id"],[]))=="完整支持" for x in pack["approved"]):
                raise Blocked("未获得独立机构对同件藏品的完整旁证，严格模式未出片。")
        if len(pack["approved"]) < 2:
            raise Blocked("重新核验后有效依据不足两条，暂停制片。")
        if b.question:
            try:
                check_scope(b, pack, a, folder)
            except Blocked:
                info = pack["knowledge"]["admission"]
                if not (
                    b.auto_research
                    and a.current != "library"
                    and pack.get("scope", {}).get("supported") is False
                    and (info.get("refreshable") or any(info.get("cross", {}).values()))
                ):
                    raise
                from .supplement import fill

                fill(b, pack, a, folder, log)
                check_scope(b, pack, a, folder)
    d = infer(b, pack, a)
    if b.personalize:
        from .personal import personalize
        personalize(b, pack, d, a, folder, log, check_scope)
        sources_doc(pack, folder)
    elif b.suggest:
        d["topics"] = suggest(pack["approved"], d, b.question)
        if d["topics"] and not b.question:
            d["intent"] = d["topics"][0]["question"]
            d["selected_topic"] = d["topics"][0]
            log("source", "按已核准资料选题 · " + d["intent"])
    save(folder / "direction.json", d)
    return a, pack, d


def check_scope(b, pack, a, folder):
    if a.current == "library":
        raise Blocked("新收录的文物需要文字模型制作，请选本地 Qwen 或 DeepSeek。")
    facts = {x["id"]: x["claim"] for x in pack["approved"]}
    result = a.ask(
        "问题证据核对员",
        "逐项判断材料能否回答提问的核心事实。形式、画风、时长和虚构角色要求不属于事实。"
        "注意并列子问题、人物的行动和回应都要覆盖。ids列全可用于回答和铺垫的相关依据，包含相关的器形和过程。"
        "关注观众从实物外观到历史事件的观看路线。用户明确问到外观、器形或其部位时，列出所有能在照片中同时观察到的同件形制、纹样和空间关系，让编剧有实物可讲。"
        "如用户要具体出土经过、收藏原因、用途或制作过程而材料没写，必须拒绝。不能用常识补齐。"
        '只输出 {"supported":true或false,"ids":["引用的实际编号"],"reason":"简述依据或缺口"}。',
        {"问题": b.question, "对象": pack["title"], "核准事实": facts},
        500,
    )
    ids = result.get("ids")
    ok = (
        result.get("supported") is True
        and isinstance(ids, list)
        and bool(ids)
        and all(isinstance(i, str) and i in facts for i in ids)
    )
    if ok and (getattr(b,"strict_gallery",False) or
               (getattr(b,"personalize",False) and pack.get("knowledge",{}).get("admission"))) and len(set(ids))<min(len(facts),b.duration//10):
        extra=a.ask("叙事资料编辑",
            "原问题已有直接依据。为两到五分钟的真实故事选出可补充的铺垫。"
            "仅限同件物的视觉观察路线、相关事件起因经过和结果、与主问题有联系的文字材料。"
            "排除缺乏直接关系的时间地点、并无证据的联想和同义重复的属性。"
            '只返回JSON对象，键为可补充的编号，值为该材料与问题的具体联系。没有则返回空对象。',
            {"原问":b.question,"核心依据":{k:facts[k] for k in ids},
             "候选铺垫":{k:v for k,v in facts.items() if k not in ids}},810)
        if isinstance(extra,dict):
            links={k:v[:140] for k,v in extra.items() if k in facts and k not in ids and isinstance(v,str) and len(v)>=6}
            ids=list(dict.fromkeys([*ids,*links]))
            pack["supporting_context"]=links
    if ok and getattr(b,"personalize",False) and pack.get("knowledge",{}).get("admission"):
        from .storyline import viewing_context
        background=viewing_context(pack,ids,b.question,b.duration)
        if background:
            pack.setdefault("supporting_context",{}).update(background)
            ids=list(dict.fromkeys([*ids,*background]))
    pack["scope"] = dict(
        supported=ok, ids=ids if ok else [], reason=str(result.get("reason") or "缺少有效的证据编号")[:160]
    )
    if folder is not None:
        save(folder / "dossier.json", pack)
        sources_doc(pack, folder)
    if not ok:
        raise Blocked("馆藏资料已保存，但不足以回答当前问题。" + pack["scope"]["reason"])


def direct(b, p, d, a, folder):
    key = p["case"]
    q = b.question or d.get("selected_topic", {}).get("question", "")
    if key == "ford" and d["angle"] == "工艺技术":
        raise Blocked(
            "现有福特剧院材料只支持物证史与展陈争议，无法核实这把枪的结构细节。请先补充该物的技术档案。"
        )
    if (
        key == "jar"
        and re.search("功能|干什么|用途|用来|祭祀|出土|哪一年|叫什么|年代|怎么做|制作", q)
        and not any(x["id"].startswith("U") and x["kind"] == "本体" for x in p["approved"])
    ):
        raise Blocked(
            "这张照片和同类对照无法证明本件的用途、分期、制作方法或出土地。可补展签原文，或改问可见纹样。"
        )
    if key == "bridge" and re.search("净跨|跨度|几米|多少米", q) and any(x["id"] == "B6" for x in p["held"]):
        raise Blocked("净跨存在冲突，不能用争议数据作答。请改问构造，或先核实测量口径。")
    active = {f["id"] for f in p["approved"]}
    if b.cinema or (d["style"] == "电影叙事" and not b.reuse):
        from .cinema.story import write

        return write(b, p, d, a, folder)
    if d["style"] == "档案纪实" and p.get("knowledge", {}).get("admission") and a.current != "library":
        from .archival import script

        return script(b, p, d, a, folder)
    reuse = (
        b.reuse and not b.sources and not b.pages and not (folder / "input.jpg").exists() and not d["child"]
    )
    cut = None
    if (
        reuse
        and key == "ford"
        and d["style"] == "电影叙事"
        and 149 <= b.duration <= 180
        and (not q or re.search("馆|故事|收藏|七十七|展|物证|纪念|电影|77", q))
    ):
        cut = film(d)
    if (
        reuse
        and b.duration <= 180
        and (
            (
                key == "bridge"
                and d["style"] == "结构图解"
                and (not q or re.search("小拱|敞肩|开孔|结构|设计|减重|泄洪|桥肩|拱券", q))
            )
            or (
                key == "jar"
                and d["style"] in ("艺术赏析", "结构图解")
                and (not q or re.search("椭圆|投影|圈|纹|美术|图案|构图|视角|绘画", q))
            )
        )
    ):
        cut = series(key, d)
    if cut and not all(set(x["evidence"]) <= active for x in cut):
        cut = None
    brief = {k: d[k] for k in ("style", "secondary", "angle", "depth", "intent", "lens")}
    brief["题名"] = p["title"]
    brief["命题"] = {f["id"]: f["claim"] for f in p["approved"]}
    brief["限制"] = p["limits"]
    if d.get("revision_note"):
        brief["重写提示"]="保留原问、时长、必答分问和核准依据。换一个具体观察角度开场，避免此前问题。退回说明本身不是事实。"+d["revision_note"]
    if p["case"] == "jar" and "J6" in brief["命题"]:
        from .explain import GEOMETRY
        brief["实验约定"] = GEOMETRY
    if d.get("creative_brief"):
        brief["导演约定"] = d["creative_brief"]
        brief["必答分问"] = d.get("required", d.get("selected_topic", {}).get("required", []))
        brief["核心依据"] = d.get("selected_topic", {}).get("evidence", p.get("scope", {}).get("ids", []))
    title = {"ford": "七十七年", "jar": "圆，在转身时", "bridge": "桥上的四处留白"}.get(key, p["title"][:15])
    if not cut:
        if a.current == "library":
            raise Blocked("当前组合需要新写剧本。请选本地模型或 DeepSeek，或沿用片段库示例参数。")
        return write_new(brief, b, p, a, folder)
    if a.current != "library":
        choice = a.ask(
            "导演与改编编剧",
            "对既有镜头序列写个性化开场，用一个好奇的口语问题概括真正的疑问，不得加入新史实和任何回答。"
            '结合切入点选表达方法。结尾的追问供观众延伸思考。仅输出 {"opening":"8至21个汉字的疑问句，以？结束",'
            '"method":"说明镜头怎样回应观众问题","followup":"一个延伸问题"}。',
            dict(brief, 已有镜头=[s["label"] for s in cut], 首句=cut[0]["lines"][0]["text"]),
            460,
            True,
        )
        opening = str(choice.get("opening", ""))
        if re.fullmatch(r"[\u4e00-\u9fff，、]{8,21}？", opening) and not re.search(
            r"第一|最|唯一|古人|祭祀|发明|年|战争|朝代|祖先|杀死", opening
        ):
            cut[0]["lines"][0]["text"] = opening
        d["method"] = str(choice.get("method", ""))[:170]
        d["followup"] = str(choice.get("followup", ""))[:90]
    else:
        d.update(method="直接按已编排的镜头节奏剪辑", followup="哪些结论需要再回到原件或展签核实？")
    return title, cut, "分镜库改编"


def write_new(brief, b, p, a, folder):
    style = brief["style"]
    cinema = style in ("电影叙事", "绘本故事")
    if brief.get("必答分问") and not cinema:
        from .spoken import compose_sequence
        return compose_sequence(brief,b,p,a,folder,select_visual)
    count = math.ceil(b.duration / (6.6 if cinema else 9.0 if brief.get("必答分问") else 7.7))
    log = a.log
    valid = {f["id"]: f for f in p["approved"]}
    structure = a.ask(
        "视觉导演",
        "设计一条从观众疑问抵达明确回答的四幕线索。证据不支持的提问只能明确回答现有资料未给出，严禁推断性能和局限。"
        "每幕只从命题中选用内容并标明编号。电影和绘本只可设计两位虚构成年角色，给出固定外观衣着。其他风格只有旁白。"
        '输出 {"title":"中文片名","acts":["引子","发现","转折","答案"],"cast":"两位外貌衣着与称呼","method":"视觉策略","followup":"延伸提问"}。',
        brief,
        710,
        True,
    )
    if not isinstance(structure.get("acts"), list) or len(structure["acts"]) != 4:
        raise ModelError("导演需要给出完整四幕")
    save(folder / "treatment.json", structure)
    cues = []
    for act, outline in enumerate(structure["acts"]):
        num = round(count * (act + 1) / 4) - len(cues)
        issue = ""
        for attempt in range(3):
            payload = dict(
                brief,
                全片=structure,
                幕次=act + 1,
                本幕=outline,
                承接=[[s["label"],s["lines"][0]["text"],s["camera"],s["action"]] for s in cues[-3:]],
                前文已讲=[s["lines"][0]["text"] for s in cues[:-3]],
                镜数=num,
                上次错误=issue,
            )
            raw = a.ask(
                "分镜编剧",
                "只写本幕，严格按镜数输出中文。每镜头只一句完整的人声，叙述约二十二至二十八字，短对白可以更短。首幕提出具体问题，第四幕明确回答。"
                "不得把观看提示或导演术语写成口播；画面只取核准命题明说的部位，构造和装饰不得靠臆测，不能虚构隐藏细节。"
                "保持空间方向、人物和物体位置。承上镜切出动作，写出这一镜起点、变化、停点和切出动机。"
                "每句紧扣可见主体与证据，不重复前文或用泛泛赞美拖延。结尾必须把必答分问逐项说清楚。"
                "原理图分离实物观察和示意，构图用具体部位，不能虚构内部。人物镜写明表情、目光、手势的连续变化。"
                "若为电影叙事或绘本故事，每幕须有虚构演员的对白镜头，以演绎标注，用角色名表示说话人。"
                "史实、原理、观察、对照均需引对应命题编号。禁捏造参数、藏品身份或真实人物对白。与命题不符的纲要一律剔除。"
                "如果没有局限或定量数据，只能说材料没有提及，不能推测。疑问句也要附所问的证据编号。"
                "电影与绘本可以交错使用两名虚构成年人的日常对话，动作与情绪要承接。真人演绎仅允许现代展厅里虚构观众单人近景或空镜，"
                "不画历史人物。原理与档案片用旁白。"
                '输出 {"shots":[["镜名","史实/观察/原理/演绎/待考/对照","一个编号如B1","旁白或角色名","平静/好奇/紧张/轻快/低声/坚定/感慨",'
                '"台词","具体可见的环境、主体及构图","从开始到结束的表情或动作变化","景别与运镜","具体音效"]]}。'
                "每个数组恰好十列，斜杠处均选一项。"
                + ("本片必须只用旁白，不能有角色对话，不允许演绎。" if not cinema else ""),
                payload,
                min(5900, 240 * num + 500),
                True,
            )
            try:
                rows = raw["shots"]
                if len(rows) != num:
                    raise ValueError("镜头数量应为" + str(num))
                unit = []
                for x in rows:
                    if isinstance(x, dict):
                        x = [
                            x[k]
                            for k in [
                                "镜名",
                                "类别",
                                "编号",
                                "角色",
                                "情绪",
                                "台词",
                                "画面",
                                "动作",
                                "镜头",
                                "音效",
                            ]
                        ]
                    title, kind, fid, who, tone, line, frame, action, camera, sound = x
                    if not cinema and who in ("旁白", "解说", "解说员", "画外音", "旁白者"):
                        who = "旁白"
                    tone = {
                        "沉静": "平静",
                        "疑惑": "好奇",
                        "温和": "平静",
                        "惊讶": "好奇",
                        "感叹": "感慨",
                        "严肃": "坚定",
                    }.get(tone, tone)
                    if len(camera) < 2:
                        camera += "镜头"
                    if len(sound) < 2:
                        sound = "环境底声"
                    if isinstance(fid, list):
                        fid = " ".join(fid)
                    ids = [i.upper() for i in re.findall("[a-zA-Z][0-9]+", fid)]
                    if (not ids and kind != "演绎") or set(ids) - valid.keys():
                        raise ValueError("须从已核准命题中选用正确的原编号")
                    if not cinema and (kind == "演绎" or who != "旁白"):
                        raise ValueError("只用旁白，不可编造情节")
                    if len(line) > 34 or not re.search(r"[\u4e00-\u9fff]", line):
                        raise ValueError("请改用短中文句子")
                    visual, motif = select_visual(style, p, ids, kind, folder, act, len(cues) + len(unit))
                    if visual != "h3":
                        who = "旁白"
                    ShotText(
                        label=title,
                        kind=kind,
                        evidence=ids,
                        speaker=who,
                        tone=tone,
                        line=line,
                        frame=frame,
                        action=action,
                        camera=camera,
                        sound=sound,
                        visual=visual,
                        motif=motif,
                    )
                    unit.append(
                        beat(
                            title,
                            kind,
                            " ".join(ids),
                            line,
                            visual,
                            motif,
                            frame,
                            action,
                            camera,
                            sound,
                            tone,
                            who,
                            cast=str(structure.get("cast", ""))[:270],
                        )
                    )
                if cinema and not any(
                    s["kind"] == "演绎" and s["lines"][0]["speaker"] != "旁白" for s in unit
                ):
                    raise ValueError("电影和绘本要有连续表演，本幕必须写出虚构角色名下的演绎台词")
                cues.extend(unit)
                save(folder / "draft.json", cues)
                break
            except (ValueError, KeyError, TypeError) as e:
                issue = str(e)[:160]
                save(
                    folder / f"format-{act}-{attempt}.json",
                    {
                        "reason": issue,
                        "sample": raw.get("shots", [])[:1] if isinstance(raw.get("shots"), list) else [],
                    },
                )
                log("warning", f"第 {act + 1} 幕未过格式校验，校正镜数、字数或来源编号")
        else:
            raise Blocked("编剧连续未通过结构校验，已保存通过的幕。可换模型后重试。")
    edit_dialogue(cues, p, brief, a, folder)
    return str(structure.get("title") or p["title"])[:16], cues, "新写四幕"


def edit_dialogue(cues, pack, brief, a, folder):
    """合并审读四幕，消除各幕重复开场、口播编号和分镜分类错误，再交独立审校。"""
    approved = {f["id"]: f for f in pack["approved"]}
    for base in range(0, len(cues), 22):
        chunk = cues[base : base + 22]
        data = dict(
            brief,
            台词=[
                [base + i + 1, s["label"], s["kind"], s["evidence"], s["lines"][0]["text"]]
                for i, s in enumerate(chunk)
            ],
        )
        data["上段结尾"] = [s["lines"][0]["text"] for s in cues[max(0, base - 2) : base]]
        res = a.ask(
            "对白编辑",
            "逐句润色，整理成自然连贯的完整短片，去掉重复，具体回答问题。保留镜号、情节与发言人。"
            "旁白每句二十二到二十八个中文字，人物对白可短。绝不口播字母编号。不得增加新事实，尤其不能推断结构的具体操作和性能。"
            "本体或情境文献中记载的内容标史实；照片才是观察；公式和原理注明原理；演绎保留演绎。"
            '每镜至少对应一条命题，可添加确实涉及的其他命题。输出 {"lines":[[镜号数字,"中文台词","史实/原理/对照/观察/待考/演绎","编号，多个用空格"]]}。'
            "镜头顺序和数量严格不变。",
            data,
            min(6000, 120 * len(chunk) + 400),
            True,
        )
        rows = res.get("lines", [])
        if len(rows) != len(chunk):
            raise Blocked("对白编辑遗漏镜头，请重试编剧")
        for index, (s, row) in enumerate(zip(chunk, rows), base + 1):
            number, line, kind, fids = row
            if int(number) != index:
                raise Blocked("镜号次序不符")
            ids = list(dict.fromkeys(re.findall(r"[A-Z][0-9]+", str(fids))))
            if set(ids) - approved.keys() or (not ids and s["kind"] != "演绎"):
                raise Blocked("对白引用了无效命题")
            if s["kind"] == "演绎":
                kind = "演绎"
            elif kind not in ("史实", "原理", "对照", "观察", "待考"):
                raise Blocked("对白类型不正确")
            if kind == "观察" and ids and all(approved[k]["kind"] in ("本体", "情境") for k in ids):
                kind = "史实"
            if not 3 <= len(line) <= 34 or re.search("[a-zA-Z]", line):
                raise Blocked("旁白请用简短中文，不可朗读外文编号")
            s["lines"][0]["text"] = line
            s.update(evidence=ids, kind=kind)
            if s["visual"] != "h3":
                s["visual"], s["motif"] = select_visual(brief["style"], pack, ids, kind, folder, 0, index - 1)
    pace(cues, brief, a)
    save(folder / "edited.json", cues)


def pace(cues, brief, a):
    """跨幕近重复检查，只重写重复的旁白。"""
    from difflib import SequenceMatcher

    seen = []
    fix = []
    for i, s in enumerate(cues, 1):
        l = s["lines"][0]
        plain = re.sub("[，、。！？ ]", "", l["text"])
        if l["speaker"] == "旁白" and any(
            plain == v or (len(v) >= 9 and (v in plain or SequenceMatcher(None, v, plain).ratio() > 0.69))
            for v in seen
        ):
            fix.append(i)
        seen.append(plain)
    if not fix:
        return
    a.log("write", f"发现 {len(fix)} 条重复旁白，改写为连续的观察或追问")
    res = a.ask(
        "口语与节奏编辑",
        "改写重复的镜头。避免复述，采用邀请观众观察、提出实验、比较误读、回答开场问题等不同技巧。"
        "各镜沿用原证据，不添加没有根据的判断，不能说“资料记载”或者“这是资料的说法”。"
        '禁字母编号。每句 12 到 24 字，保留前后顺序。仅输出待改镜头 {"changes":[[镜号数字,"新台词"]]}。',
        dict(
            brief,
            序列=[[i + 1, s["evidence"], s["lines"][0]["text"]] for i, s in enumerate(cues)],
            待改=fix,
        ),
        min(4500, 300 + len(fix) * 90),
        True,
    )
    for num, text in res.get("changes", []):
        if (
            int(num) in fix
            and isinstance(text, str)
            and 5 <= len(text) <= 30
            and not re.search("[a-zA-Z]", text)
        ):
            cues[int(num) - 1]["lines"][0]["text"] = text
    texts = [s["lines"][0]["text"] for s in cues if s["lines"][0]["speaker"] == "旁白"]
    if len(set(texts)) != len(texts):
        raise Blocked("旁白跨幕重复，需重新撰写")


def select_visual(style, p, ids, kind, folder, act, index):
    if style in ("电影叙事", "绘本故事") and (kind == "演绎" or index % 3 != 2):
        return "h3", "actor"
    if "长信宫灯" in p["title"] and style == "结构图解":
        words = "".join(f["claim"] for f in p["approved"])
        if all(k in words for k in ("中空", "右臂", "灯罩", "跪坐", "铭文", "鎏金")) and re.search("烟尘|灰尘",words):
            return "diagram", "lamp"
    if p["case"] == "bridge":
        opts = {
            "B1": ["history"],
            "B2": ["span", "shoulder", "count", "rhythm"],
            "B3": ["parallel", "ribs"],
            "B4": ["mass", "flow", "compare", "load"],
            "B5": ["protect"],
        }.get(next(iter(ids), ""), ["hero"])
        return "bridge", opts[index % len(opts)]
    if p["case"] == "jar" and not (folder / "input.jpg").exists():
        opts = (
            ["plane", "tilt", "cos", "rewind"]
            if "J6" in ids
            else ["neck", "ears"]
            if "J1" in ids
            else ["lines", "palette", "hero", "gaze"]
        )
        return "jar", opts[index % len(opts)]
    if (folder / "input.jpg").exists() and index % 2 == 0:
        return "photo", "observe"
    return ("diagram", "nodes") if style == "结构图解" else ("archive", "record")


def check(shots, pack):
    active = {x["id"]: x for x in pack["approved"]}
    for i, s in enumerate(shots, 1):
        ids = set(s["evidence"])
        if ids - active.keys() or (not ids and s["kind"] != "演绎"):
            raise Blocked(f"镜头 {i} 缺少可用出处")
        if s["kind"] == "史实" and not any(active[z]["kind"] in ("情境", "本体") for z in ids):
            raise Blocked(f"镜头 {i} 把观察、推理或同类对照当成史实")
        if s["kind"] == "观察" and not any(active[z]["kind"] == "观察" for z in ids):
            raise Blocked(f"镜头 {i} 缺少观察依据")
        text = s["label"] + " ".join(l["text"] for l in s["lines"]) + " " + s.get("caption", "")
        # 新增的确切年份或测量值必须包含在该镜自己的证据里。
        # 仅拦截明确格式，不把概念性数量、图纸参数或虚构台词视作测量记录。
        if s["kind"] != "演绎":

            def digits(value):
                return value.translate(str.maketrans("〇零一二三四五六七八九", "00123456789"))

            supported = digits(" ".join(active[z]["claim"] for z in ids))
            for value in re.findall(r"(?<![0-9])(?:[12][0-9]{3}|[0-9]+[.][0-9]+)(?![0-9])", digits(text)):
                if not re.search(r"(?<![0-9])" + re.escape(value) + r"(?![0-9])", supported):
                    raise Blocked(f"镜头 {i} 的数字 {value} 不在所引证据内")
        if pack["case"] == "bridge" and re.search(r"37[.．](02|35)|三十七点", text):
            raise Blocked("净跨数据尚有争议")
        if pack["case"] == "jar" and re.search("祭祀|储粮|轮制|盘筑|这件.{0,6}(半山|马厂)|出土于", text):
            raise Blocked("把类比或用途推测当成本件事实")
        if pack["case"] == "ford" and re.search("1942.{0,8}(入藏|捐赠)|独立战争", text):
            raise Blocked("事件或年代有误")
    return True


def audit(title, shots, pack, d, a, folder, mode):
    check(shots, pack)
    if a.current == "library":
        return {"method": "内置策展 + 编号和字段约束，未调用实时模型", "issues": []}
    fixed = mode == "分镜库改编"
    movie = mode == "原创微电影"
    rounds = 5 if movie or mode=="馆藏档案纪实" else 3
    changed = set()
    history = []
    for n in range(rounds):
        if mode == "新写四幕":
            from .explain import assign
            from .claim_limits import classify
            classify(shots,pack)
            assign(shots, pack)
            save(folder / "draft.json",shots)
        body = {
            "题目": d["intent"],
            "片名": title,
            "边界": pack["limits"],
            "证据": {f["id"]: f["claim"] for f in pack["approved"]},
            "镜头": [
                [
                    i,
                    s["kind"],
                    s["evidence"],
                    s["label"],
                    " ".join(
                        (l["speaker"] + "说 " if pack.get("artifact_ref") else "") + l["text"]
                        for l in s["lines"]
                    ),
                    s.get("caption", ""),
                    s["frame"],
                    s["action"],
                ]
                for i, s in enumerate(shots, 1)
            ],
        }
        if fixed:
            # 只把新增内容交给语义复审。固定镜头仍需在 check 中逐条匹配当次通过的证据。
            body["已编辑审核的后续内容"] = [s["label"] for s in shots[1:]]
            body["镜头"] = body["镜头"][:1]
        if movie:
            body["创作口径"] = (
                "全部虚构人物对白与表演标注剧情演绎。可对史实作现代口语化意译。假想、商量、条件句、情绪、道具、动作的先后不代表主张真实发生过。旁白是事实陈述。不得将道具展示为原牍摹本。请一次穷尽所有具体可证伪的错误，对比主语、年代、地点、原文和结局。"
            )
            if n:
                body["仅复核以下变更镜号"] = sorted(changed)
                body["镜头"] = [x for x in body["镜头"] if x[0] in changed]
        res = a.ask(
            "独立史实审校员",
            "复核剧本对证据的忠实性。每行依次为序号、类别、出处、标题、台词、屏幕文字、构图及动作。"
            "演绎有虚构标注，允许虚构人物及日常对白，但不可虚构历史事实；物证与展示、对照与原件须分开。"
            "连读前后镜，检查理想模型能否用于实物。实验结果不能当作文物测量或补足背面资料。"
            "允许提问、概念隐喻、图解和已标注的模拟参数。不以缺少文学细节的出处为错。"
            "只检查镜头中台词与史实冲突或无证据的断言。开场疑问无需直接给出答案，片名和镜名是创作标题。"
            '只报告具体矛盾或越界断言，必须指出原话与对应证据。无错返回 {"issues":[]}。有错则输出 '
            '{"issues":[{"index":镜号数字,"reason":"具体错误","line":"建议替换的完整短台词"}]}。',
            body,
            1200,
        )
        if not isinstance(res.get("issues"), list):
            raise ModelError("缺少审校结论")
        if movie and a.current == "local" and res["issues"]:
            from .cinema.local_script import verify_flags

            try:
                res = verify_flags(a, body, res)
            except ValueError as exc:
                raise Blocked("独立审校没有返回可验证的结论。" + str(exc)[:80]) from exc
        if movie and pack["case"] == "letters":
            from .cinema.story import letter_conflicts

            conflicts = letter_conflicts(shots, changed)
            for extra in conflicts:
                other = next(
                    (item for item in res["issues"] if str(item.get("index")) == str(extra["index"])), None
                )
                if other is None:
                    res["issues"].append(extra)
                else:
                    other["reason"] = extra["reason"] + str(other.get("reason", ""))
                    other["line"] = ""
        # 不把初审结论交给下一位评审。改词也可能改变后一镜代词的指向。
        scope = [1] if fixed else list(range(1, len(shots) + 1))
        checks, flagged = relations.review(shots, pack, a, scope)
        from .binding import find as find_bindings
        bindings = find_bindings(shots, pack)
        if any(row["index"] not in scope for row in bindings):
            raise Blocked("固定分镜中的持物动作缺少依据，须核对原稿。")
        flagged = [*flagged, *bindings]
        by_index = {}
        for issue in res["issues"] + flagged:
            if not isinstance(issue, dict) or not str(issue.get("index", "")).isdigit():
                raise Blocked("审校未给出有效镜号")
            index = int(issue["index"])
            if index not in scope:
                raise Blocked("审校意见超出复核范围")
            prev = by_index.get(index)
            if prev:
                issue = {
                    **issue,
                    "reason": str(prev.get("reason", "")) + " / " + str(issue.get("reason", "")),
                }
            by_index[index] = issue
        res["issues"] = list(by_index.values())
        res["relations"] = checks
        history.append(checks)
        a.log("review", f"事实关系复核第 {n + 1} 轮 · {len(checks)} 镜，关系退回 {len(flagged)} 镜")
        save(folder / f"review-{n}.json", res)
        if any(row["status"] == "缺证" for row in checks):
            raise Blocked("事实关系缺少可用证据，请核查本镜来源后再制作")
        if not res["issues"]:
            return {
                "method": a.current
                + (
                    " 开场独立复核、固定分镜编辑核查、全片证据编号检查"
                    if fixed
                    else " 全片独立复核与编号检查"
                ),
                "rounds": n + 1,
                "relations": history,
                "issues": [],
            }
        if n == rounds - 1:
            break
        if mode=="新写四幕" and d.get("required") and not any(s.get("asset") or s.get("plate") for s in shots):
            # 逐句替换会让画面停留在旧道具上。退回统稿人核对整段，下一轮仍独立审全部镜头。
            from .scriptdesk import joint_repair
            joint_repair(shots,pack,d,a,folder,res["issues"])
            check(shots,pack)
            a.log("review","按史审定位联改解说、镜名和动作，再核对全片。")
            continue
        target = set()
        for issue in res["issues"]:
            i = int(issue["index"]) - 1
            if not 0 <= i < len(shots):
                raise Blocked("请核查审校意见中的镜号")
            if movie and n and (i + 1) not in changed and not any(x["index"] == i + 1 for x in flagged):
                raise Blocked("复核镜号与本轮变更不一致")
            target.add(i + 1)
            s = shots[i]
            if mode == "原创微电影":
                from .cinema.story import revise

                revise(s, issue, pack, a)
                continue
            if "asset" in s or len(s["lines"]) != 1 or not 3 <= len(issue.get("line", "")) <= relations.LINE_MAX:
                raise Blocked("须人工检查既有镜头或修改证据。" + str(issue.get("reason"))[:90])
            s["lines"][0]["text"] = issue["line"]
            if mode in ("新写四幕","馆藏档案纪实"):
                for field in ("frame","action"):
                    if issue.get(field):
                        if not isinstance(issue[field],str) or not 2 <= len(issue[field].strip()) <= 260:
                            raise Blocked("修订的画面指令缺失或超长")
                        s[field]=issue[field].strip()
        changed = target
        if movie and not pack.get("artifact_ref"):
            from .cinema.drama import reblock
            changed.update(reblock(shots,folder))
        if mode == "馆藏档案纪实":
            from .archival import bind_lines, narration_weight
            from .narrative import refine

            allowed = pack.get("scope", {}).get("ids")
            active = {x["id"]: x["claim"] for x in pack["approved"] if not allowed or x["id"] in allowed}
            if (folder / "writing-input.json").exists():
                task = load(folder / "writing-input.json")
            else:
                # 单独复核已有镜头时也按原问题重建应答清单。
                from .continuity import focus
                task = {"提问":d["intent"],"片长秒":max(120,len(shots)*8),"本段依据":active}
                task["要点"] = focus(a, task)
                save(folder / "writing-input.json", task)
            task["已判越界，严禁重新写入"]=[{"镜":item["index"],"原因":item["reason"][:165]} for item in res["issues"]]
            updated, _ = refine(a, [s["lines"][0]["text"] for s in shots], active, task=task,limit=8 if task.get("已核图版") else 5,
                                record=lambda rows:save(folder / f"editing-{n + 1}.json",rows))
            for s, line in zip(shots, updated):
                s["lines"][0]["text"] = line
                s["seconds"] = narration_weight(line)
            bind_lines(shots, active, a)
        check(shots, pack)
        if movie:
            save(folder / "draft.json", shots)
        a.log("review", "修订被标记的镜头后重新独立核验")
    raise Blocked("多轮修订后仍有未解决的史实问题，请查看审校意见")


def timeline(shots, seconds):
    total = seconds * 24
    weights = [
        s.get("seconds", max(6, min(9, 2 + 0.21 * sum(len(l["text"]) for l in s["lines"])))) for s in shots
    ]
    pos = 0
    for i, (s, w) in enumerate(zip(shots, weights), 1):
        stop = round(total * sum(weights[:i]) / sum(weights))
        s.update(index=i, start=pos, end=stop, frames=stop - pos)
        if "asset" in s:
            for l in s["lines"]:
                l["start"] *= seconds / 165
                l["end"] *= seconds / 165
        pos = stop
    return shots


def _retry_explanation(reason):
    # 仅重写可改的表达问题，缺证、模型故障和固定镜头不靠换稿绕过。
    return reason.startswith(("完整口播复核未通过","解说稿结构未通过","声画统稿未通过检查",
                              "终稿仍有问题","审核指出的解说或画面没有得到修订","多轮修订后仍有未解决的史实问题")) and not re.search(
        "缺证|无核准|证据不足|缺少可用证据|没有可用出处|无可用证据|需要补证|图版|实物参考|固定镜头", reason)


def compose(b, p, d, a, folder, log, *, voice_preview=False, working_copy=None, proof_copy=None):
    log("write", "确定视觉语法与故事结构")
    # 档案片若局部改写耗尽，允许全新编排。仍需通过同一组完整校验。
    archival = bool(
        p.get("knowledge", {}).get("admission")
        and d["style"] == "档案纪实"
        and not b.cinema
        and a.current != "library"
    )
    explainer=bool(not archival and b.draft_only and b.personalize and not b.reuse and not b.cinema
                   and a.current!="library" and d.get("required") and not p.get("artifact_ref")
                   and d["style"] in ("结构图解","艺术赏析"))
    attempts = 3 if archival else 2 if explainer else 1
    if proof_copy is not None:
        if not explainer or working_copy is not None or voice_preview:
            raise Blocked("解说复审仅允许独立分镜预演。")
        attempts = 1
    if working_copy is not None:
        if not archival or not b.draft_only or b.reuse or voice_preview:
            raise Blocked("重审档案初稿只允许独立分镜预演，不能直接制作。")
        attempts=1
    if getattr(b,"strict_gallery",False) and not archival:
        raise Blocked("多角度严格模式适用于联网检索的馆藏档案纪实。")
    if archival and getattr(b,"strict_gallery",False):
        from .archival import prepare_images
        for trial in range(3):
            try:
                prepare_images(b,p,a,folder)
                break
            except Blocked as exc:
                if trial==2:
                    raise
                prior=folder/"image-search.json"
                if prior.exists():
                    prior.replace(folder/f"image-search-{trial+1}.json")
                log("source",f"自动补检图版 {trial+2}/3，不占用编剧修订次数 · {exc}")
    for attempt in range(attempts):
        try:
            if proof_copy is not None:
                from copy import deepcopy
                title, shots, mode = proof_copy["title"], deepcopy(proof_copy["shots"]), "新写四幕"
                for s in shots:
                    for k in ("index","frames","start","end","seconds"):
                        s.pop(k, None)
                check(shots,p)
            elif working_copy is None:
                title, shots, mode = direct(b, p, d, a, folder)
            else:
                from .recheck import rework
                title, shots, mode = rework(*working_copy,p,d,a,folder)
            if (folder / "treatment.json").exists() and mode == "新写四幕":
                tr = load(folder / "treatment.json")
                for k in ["method", "followup"]:
                    d[k] = str(tr.get(k, ""))[:180]
            save(folder / "direction.json", d)
            save(folder / "draft.json", shots)
            staged=bool(d.get("required") and not b.reuse and a.current!="library")
            if staged and mode in ("新写四幕","原创微电影"):
                from .scriptdesk import edit
                from .draftchecks import issues
                if issues([],p,title=title):
                    title=p["title"][:16]
                save(folder/"pre-edit.json",shots)
                edit(shots,p,d,a,folder,mode)
                save(folder/"draft.json",shots)
            log("review", f"检查 {len(shots)} 镜的台词、动作与证据")
            if archival and not attempt and b.reuse and (folder/"voice-recovery.json").exists():
                review=load(folder/"voice-recovery.json")
                for shot,rel in zip(shots,review["relations"][-1],strict=True):
                    if shot["lines"][0]["text"]!=rel["line"]:
                        raise Blocked("接续任务台词发生变化，须重新审校")
                    if rel["evidence"] and rel["evidence"] not in shot["evidence"]:
                        shot["evidence"].append(rel["evidence"])
                check(shots,p)
            else:
                review = audit(title, shots, p, d, a, folder, mode)
            if staged:
                from .scriptdesk import readback
                if mode=="原创微电影":
                    from .echoes import for_shots
                    save(folder/"dialogue-review.json",for_shots(shots))
                readtime = b.duration if mode=="新写四幕" else None
                problems=readback(shots,p,d,a,folder,1,seconds=readtime)
                for revision in range(2,4 if mode=="新写四幕" else 3):
                    if not problems or mode not in ("新写四幕","原创微电影") or p.get("artifact_ref"):
                        break
                    from .scriptdesk import edit
                    from copy import deepcopy
                    previous=deepcopy(shots)
                    if revision>2 and (folder/"editor-return.json").exists():
                        save(folder/f"editor-return-{revision-1}.json",load(folder/"editor-return.json"))
                    log("review","按观众终审意见联改台词和画面，重做独立史审")
                    edit(shots,p,d,a,folder,mode,advice=problems)
                    save(folder/"draft.json",shots)
                    for prior in folder.glob("review-*.json"):
                        prefix="initial-" if revision==2 else f"round-{revision-1}-"
                        save(folder/(prefix+prior.name),load(prior))
                    review=audit(title,shots,p,d,a,folder,mode)
                    if mode=="新写四幕" and previous==shots:
                        log("review","统稿没有产生有效变化，保留上一轮退回意见。")
                        break
                    if mode=="原创微电影":
                        save(folder/"dialogue-review.json",for_shots(shots))
                    problems=readback(shots,p,d,a,folder,revision,seconds=readtime)
                if problems:
                    raise Blocked("终稿仍有问题 · "+" / ".join(problems)[:160])
                review["answers"]=load(folder/"answer-audit.json")["answers"]
                if mode=="新写四幕":
                    from .draftchecks import plan_pauses
                    plan_pauses(shots,b.duration)
            if mode == "馆藏档案纪实":
                passes = [row for file in sorted(folder.glob("editing-*.json")) for row in load(file)]
                if (not passes or passes[-1]["lines"] != [s["lines"][0]["text"] for s in shots]
                    or passes[-1]["edits"] or not passes[-1]["checks"]
                    or any(x["status"]!="通过" for x in passes[-1]["checks"])):
                    raise Blocked("末次叙事审查与待播台词不一致，停止出片。")
                review["continuity"] = [row["checks"] for row in passes if row["checks"]]
                log("review", "人物指代、叙事连贯及逐项回答通过，已核对最终台词")
                from .prose import quote_repeats, units, direct_performance
                final_lines=passes[-1]["lines"]
                task=load(folder/"writing-input.json")
                if quote_repeats(final_lines,task["本段依据"].values(),task["对象"]):
                    raise Blocked("终稿仍存在复用引文。")
                review["writing"]=dict(spoken_units=sum(map(units,final_lines)), repeated_quotes=0,
                    initial_repeats=quote_repeats(load(folder/"first-script.json"),task["本段依据"].values(),task["对象"]))
                if "口播预算" in task:
                    pairs=[row for row in passes[-1]["checks"] if row["item"]=="相邻语义"]
                    if [row["pair"] for row in pairs]!=[[i,i+1] for i in range(1,len(shots))] or any(
                        row["before"]!=final_lines[i] or row["after"]!=final_lines[i+1] for i,row in enumerate(pairs)):
                        raise Blocked("相邻镜头复核没有覆盖全部终稿。")
                    review["writing"].update(allocation=task["分配记录"],arc=task["故事设计"],adjacent=len(pairs))
                    review["writing"]["allocation"]["实际引用"]={str(i):shots[i-1]["evidence"] for i in range(len(shots)-2,len(shots)+1)}
                    if p.get("official_photo") and not p.get("gallery"):
                        from .exhibit import arrange
                        review["writing"]["views"]=arrange(shots)
                    direct_performance(a,shots)
                if voice_preview:
                    from .audio import dub
                    dub(folder,dict(mode=mode,case=p["case"],duration=b.duration,shots=shots,direction=d,review=review),log)
            break
        except Blocked as exc:
            if attempt + 1 == attempts or (explainer and not _retry_explanation(str(exc))):
                raise
            archive = folder / ("writing-attempt-" + str(1+len(list(folder.glob("writing-attempt-*")))))
            archive.mkdir(exist_ok=False)
            if not p.get("gallery") and (folder/"image-search.json").exists():
                (folder/"image-search.json").replace(archive/"image-search.json")
            for pattern in (
                *(("radio-*.json","shape-*.json","editor-*.json","fact-repair-*.json",
                   "initial-review-*.json","round-*-review-*.json","pre-edit.json","treatment.json",
                   "answer-audit-*.json") if explainer else ()),
                "first-script.json",
                "voice-recovery.json",
                "grounded-script.json",
                "woven.json",
                "literary-script.json",
                "draft.json",
                "review-*.json",
                "answer-audit*.json",
                "language-edit.json",
                "editing-*.json",
                "writing-input.json",
            ):
                for src in folder.glob(pattern):
                    src.replace(archive / src.name)
            save(archive / "reason.json", {"reason": str(exc)})
            if explainer:
                d["revision_note"]=str(exc)[:400]
            log("review", f"局部修订失败，保留退回记录并重新编排第 {attempt + 2} 稿 · {exc}")
    plan = dict(
        title=title,
        duration=b.duration,
        fps=24,
        mode=mode,
        case=p["case"],
        direction=d,
        review=review,
        shots=shots if review.get("pace") else timeline(shots, b.duration),
    )
    if mode == "馆藏档案纪实" and p.get("gallery"):
        from .sight import arrange
        arrange(plan,p,folder,log,getattr(b,"strict_gallery",False))
    elif getattr(b,"strict_gallery",False):
        raise Blocked("当前创作路径未产生可核对的真实图版。")
    if mode == "原创微电影":
        from .cinema.story import complete

        if d.get("required") and not p.get("artifact_ref"):
            from .performance import direct as direct_lines
            direct_lines(shots,a,folder)
        complete(plan, folder, b)
        if p.get("artifact_ref"):
            from .cinema.tally import attest

            plan["artifact_ref"] = p["artifact_ref"]
            attest(plan)
    documents(plan, p, folder)
    return plan


def clock(f):
    t = round(f / 24 * 1000)
    return f"{t // 60000:02}:{t // 1000 % 60:02}.{t % 1000:03}"


def sources_doc(p, folder):
    buf = ["# " + p["title"] + " · 证据账本", "", *["- " + s for s in p["limits"]]]
    if plate := p.get("official_photo"):
        buf += [
            "",
            "[馆藏摄影 · " + plate["publisher"] + "](" + plate["url"] + ")",
            "原图 SHA-256　" + plate["sha256"],
        ]
    if info := p.get("research"):
        buf += [
            "",
            "联网核验　" + info["status"],
            "来源页 SHA-256　" + info["source"]["sha256"],
            "读取时间　" + info["source"]["fetched"],
            "复核范围　" + info.get("review", ""),
        ]
    if info := p.get("scope"):
        buf += ["", "问题与证据　" + info["reason"]]
    if info := p.get("knowledge"):
        buf += ["", "知识库版本 " + info["version"] + " · 命中 " + ("、".join(info["ids"]) or "无")]
    if p.get("identification"):
        buf += ["", "图片线索（非证据）　" + p["identification"]["message"]]
    cross = p.get("knowledge", {}).get("admission", {}).get("cross", {})
    for conflict in p.get("knowledge",{}).get("admission",{}).get("disputes",[]):
        buf += ["","## 暂缓采用 · "+conflict["field"],
                "主文记载 "+"、".join(map(str,conflict["primary"]))+"，另一来源记载 "+"、".join(map(str,conflict["other"]))+"。不在片中取舍。",
                "["+conflict["source"]["publisher"]+"]("+conflict["source"]["url"]+")"]
    if p.get("gallery"):
        buf+=["","## 实物与图版"]
        for image in p["gallery"]:
            buf+=[f"- {image['id']} · {image['kind']} · {image['view']}　[{image['publisher']}]({image['source']}) · [图像]({image['url']})",
                  "  SHA-256 "+image["sha256"]]
    if cross:
        from .corroborate import grade
        buf += ["", "## 跨机构逐条对照"]
        for key, rows in cross.items():
            buf += [
                "",
                key + "　" + grade(rows),
            ]
            for row in rows:
                src = row["source"]
                buf += [
                    f"- [{src['publisher']}]({src['url']})　{row['status']}　{row['reason']}",
                    "  " + row["quote"],
                ]
                if row.get("covered"):
                    buf.append("  共同信息　"+row["covered"])
                if row.get("missing"):
                    buf.append("  未获旁证　"+row["missing"])
    if p.get("artifact_ref"):
        ref = p["artifact_ref"]
        buf += ["[中国国家博物馆原图](" + ref["url"] + ")", "", "SHA-256 `" + ref["sha256"] + "`", ""]
    for k, h in [("approved", "可用"), ("held", "暂缓")]:
        buf.extend(["", "## " + h])
        for x in p[k]:
            ref = p["sources"].get(x.get("source"), {})
            label = ref.get("publisher", "") + " " + ref.get("name", "")
            url = ref.get("url", x.get("source_url", ""))
            buf.extend(
                [
                    "",
                    f"### {x['id']}　{x.get('kind', '待核')}　{x['claim']}",
                    "",
                    x["reason"],
                    "原文片段　" + (x.get("excerpt") or x.get("quote"))
                    if x.get("excerpt") or x.get("quote")
                    else x.get("note", ""),
                    "",
                    f"[{label}]({url})" if url else label,
                ]
            )
    (folder / "sources.md").write_text("\n".join(buf), encoding="utf-8-sig")


def documents(plan, p, folder):
    save(folder / "plan.json", plan)
    sources_doc(p, folder)
    d = plan["direction"]
    header = [
        f"# {plan['title']}　·　{plan['duration']} 秒",
        "",
        d["intent"],
        "",
        f"{d['style']}　/　{d['angle']} × {d['secondary']}　/　{d['depth']}　/　{plan['mode']}",
        "",
        d.get("method", ""),
        "",
        *p["limits"],
        "",
    ]
    script = header.copy()
    board = header.copy()
    for s in plan["shots"]:
        title = f"## {s['index']:02}　{clock(s['start'])} — {clock(s['end'])}　{s['label']}"
        info = f"{s['kind']}　·　{' '.join(s['evidence']) or '虚构情境'}"
        cast = [
            (
                f"{clock(l['start'] * 24)} – {clock(l['end'] * 24)}　"
                if "start" in l and "end" in l and plan.get("cinema")
                else ""
            )
            + l["speaker"]
            + "（"
            + l["tone"]
            + "）　"
            + l["text"]
            for l in s["lines"]
        ]
        if s.get("emotion"):
            info += "　·　" + s["motif"] + "　·　" + s["emotion"]
        script.extend([title, "", info, "", s["action"], "", *cast, ""])
        board.extend(
            [
                title,
                "",
                info + f"　·　{s['visual']} / {s['motif']}　·　{s['frames']} 帧",
                "",
                "- 画面　" + s["frame"],
                "- 动作　" + s["action"],
                "- 摄影　" + s["camera"],
                "- 声音　" + s["sound"],
                "- 字卡　" + s.get("caption", "无"),
                *["- " + v for v in cast],
                "",
            ]
        )
    for name, buf in [("script", script), ("shots", board)]:
        (folder / (name + ".md")).write_text(
            "\n".join(buf + ["## 继续思考", "", d.get("followup", "")]), encoding="utf-8-sig"
        )
