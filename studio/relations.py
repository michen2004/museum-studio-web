"""逐镜核对台词、字卡和画面。复核意见仅供修改，修改后由总审重新送审。"""

import json
import re

from .settings import Blocked

LINE_MAX = 48

RULES = (
    "拆成主语、关系、宾语、修饰范围逐项比对。核对数量和单位到底修饰哪个对象，"
    "区分枚举的部位数与物体数、方位数，整体与局部、每个与合计、分别与共同不可互换。"
    "核对谁对谁做了什么、左右和内外、尺寸归属、时间先后、因果方向、否定和推测强度。"
    "用词和数值都来自原文也可能配错。并列不推出因果，画中内容不等于真实发生。"
)
POLICY = (
    "逐一核实动作由谁、哪侧手臂、对哪件物体实施。人的动作不能直接分配给左臂或右臂。"
    "先拆开‘除了、还、不只’中预设的动作，再分别取证。人物持物和某侧手臂有特定功能，不能拼成该侧手臂托物。"
    "核清类比、模型和实物的主语。演示须讲清影响结论的假设，不得把模拟值回填实物或将他器参数用于本件。"
    "现代台灯等生活情境若是明确对照，且不声称任何文物事实，可作无断言。声称文物也靠同一机制，必须有文物自身对应依据。"
    "你独立核对每镜旁白、对白、字卡、画面与动作。先分别提取断言，再尝试找出与证据不一致的关系。"
    + RULES
    + "只允许引用本镜列出的编号。原句仅用来核准转述，不能扩展核准命题。"
    "相邻台词只用于消解代词，绝不归到本镜，也不得给本镜提供新证据。"
    "当本镜依据是空字典时，仅可选无断言或缺证，第二、三、五项均为空字符串。"
    "演绎动作若只表现情感或犹疑且没有断言，结论用无断言。借演绎交代史实或结局却没有本镜依据则用缺证。"
    "标记为馆藏原题签时，须核对题名。只有纯题名且画面不含其他事实主张才可判无断言。任何新增字幕照常逐项核验。"
    "逐项核对条件、选项与结果。条件不能颠倒、抹去或当成已经发生。提议和实际执行须分清。"
    "遵循演绎边界。虚构的表演、道具和日常商量不需要逐字出处，"
    "但借此暗示史料未记载的回信、选择结果或真实事件，或用动作否定原文，仍须退回。"
    "画面只审可证伪的物象、部位、连接、动作等断言。布光、运镜、景别和不涉史实的表演无须文献依据。"
    "不得用构图说明反证台词，尤其不能把内部结构臆断成特定部位的外露开口。"
    "若画面或动作也表现了错误事实，退回理由必须以【画面】开头，指出错在哪里，同时改正台词。"
    "即使是反问也检查隐含前提。纯观看提示、开放问题、明确假设、虚构日常对话可以判无断言。"
    "先看再读、转向、我们来找是导演安排的观看顺序，不是文物的历史动作或人物回应，不要求史料记载观看顺序。"
    "观看者的主观审美感受、读者视线移动或明确比喻无须原文逐字出现，依托的物理特征、形态与动作必须逐项有据。"
    "先判断移动的是视线、摄影机还是实物。方向短语后接‘进入视线’等观看语境时，不得擅自补出实物移动。"
    "若实际主语易被误读，改写时明确由目光沿物件移动，不能把观看路线改成无证据的实物朝向。"
    "区分主观观感与物理结论。单说‘在我眼里显得清楚’是观感；若声称某种构造必然使它清楚，因果另须有据。"
    "有实物名词不等于一定有属性断言，含‘看似’也不能放行新增的接合、遮挡、空隙、部位方位或性能。"
    "改写时只替换无依据的部分，保留有依据的细节、观众引导和原有节奏，不将整镜压缩成标签。"
    "复读改写句，确保每个已指出的错误均已移除，尤其不要删除半句后留下失去依据的‘因此、所以’。"
    "提问句仅检查其中预设的事实，不要求当镜把答案说出来。若需修复疑问句，保留疑问功能，不得改成提前公布答案。"
    "文物、年代、结构或事件的陈述不能判无断言。绝不因属演绎而放行越界史实。"
    "引文须实际包含其所证明的动作或关系，不能截掉谓语或宾语再用残句作证。"
    "每镜给一个结论。部分不成立就退回。退回时只用本镜可证事实改写完整一句话，5到48字，"
    "保留主题、有据动作与说话人视角，剧中人物用当时口语。禁止重复原句或只改标点，不加编号或解释。"
    "若证据本身有误或本镜完全没有可据以纠正的事实，判缺证。"
    "按指定顺序每个镜号仅出现一次，每条理由写明具体对象和对照结果，建议12到45字。"
    "严格输出一个JSON，键是每个镜号字符串，值为五个字符串的数组："
    '["通过/退回/无断言/缺证","本镜一个主要证据编号","台词主语→关系→宾语及限定",'
    '"具体对照两边的关系和理由","仅退回填改写，其余留空"]。无断言或缺证时编号和关系留空。'
    "四种结论的第四项理由一律必填，无断言须说明本镜只呈现什么、为何没有新增主张。"
)

RETRY_POLICY = (
    "本次只复核列出的一镜。上轮有误项仅用来定位格式或改写错误，不能作为证据。"
    "重新逐项比对本镜与编号内容，须完整输出五个字符串。理由要写明具体的事实关系。"
    "若已确认退回，保留退回结论，改用本镜原句中主题相符的具体关系写出可直接朗读的新句，"
    "建议12到24字。不得沿用上轮无效改写、只换标点或写修改建议。完全无据才判缺证。"
)

# 仅匹配 cinema.story.write 产生的完整静态片尾。增删任一字段、题名截断或加入
# 新字幕都不再适用。模型仍逐轮独立审查，程序只为已判「无断言」的题签补充核对记录。
_CREDIT = {
    "label": "创作说明",
    "visual": "credit",
    "actor": "",
    "kind": "演绎",
    "evidence": [],
    "seconds": 4,
    "camera": "静止片尾",
    "frame": "墨底与馆藏题名",
    "motif": "片尾",
    "action": "馆藏题名和创作说明淡入。",
    "beats": ["题名浮现。", "留出读字时间。", "弦音与字幕一同收住。"],
    "lines": [],
    "sound": "只留弦音余响",
    "emotion": "安静收尾",
}
_CREDIT_REASON = "程序核对：字卡与馆藏题名逐字一致，片尾画面与动作均为固定模板，无台词或新增主张。"

# 只硬拦截可以直接定位的数量风险。明确分配和度量的其余情况交给语义复核。
_NUM = r"[零〇一二两三四五六七八九十百千万\d]+"
_COUNT = re.compile(
    rf"({_NUM})(处|个|组|对|只|枚|件|座|条|根|块|位|面|层|排|列|尊|头|把|柄|套|幅|圈|颗|片|扇|支|段)"
)
_DIGITS = str.maketrans("零〇一二两三四五六七八九", "001223456789")


def number(s):
    s = s.translate(_DIGITS)
    if s.isdigit():
        return int(s)
    if re.fullmatch(r"\d?十\d?", s):
        a, b = s.split("十")
        return int(a or 1) * 10 + int(b or 0)
    return None


def count_risks(text, evidence):
    """找新增的集合数量或同一具体名词改数。没有数字的同义改写交给模型判断。"""
    counts = list(_COUNT.finditer(evidence))
    values = {number(m[1]) for m in counts}
    risks = []
    for m in _COUNT.finditer(text):
        n = number(m[1])
        if n is None or n < 2 or not counts:
            continue
        noun = text[m.end() : m.end() + 2]
        same = [
            x
            for x in counts
            if x[2] == m[2]
            and len(noun) == 2
            and re.fullmatch("[一-鿿]{2}", noun)
            and evidence.startswith(noun, x.end())
        ]
        if same and n not in {number(x[1]) for x in same}:
            risks.append(f"{m[0]}{noun}与同一对象的原数不符")
        elif n not in values and not any(number(x) == n for x in re.findall(_NUM, evidence)):
            risks.append(f"{m[0]}缺乏直接计数依据，不能把列举的项目数当作另一对象的数量")
    return risks


def _plain(text):
    return re.sub(r"[\W_]+", "", text)


def _visual_error(reason):
    return bool(
        re.match(r"^(?:【画面】|\[画面\]|(?:画面|构图|动作)[：:])", reason)
        or re.search(
            r"(?:画面|构图|动作)[^，。；]{0,15}(?:无据|未获支持|有误|不符|颠倒|臆断|冲突)", reason
        )
    )


def _retained_cause(item, reason, fix):
    """退回理由已指出无据因果时，阻止只删前半句却照搬相同推论。"""
    link = r"(?:因果|推出|推导|推断|归因|由此|因此|因而|所以|从而)"
    invalid = r"(?:无据|无[^。；]{0,6}证据|缺乏|不支持|不足以|不能|未说明|不成立|未经核准|越界)"
    if not re.search(rf"{link}[^。；]{{0,22}}{invalid}|{invalid}[^。；]{{0,22}}{link}", reason):
        return False
    for clause in re.findall(r"(?:因此|因而|所以|从而|由此)[^，。！？；、,;!?]{2,}", item["台词"]):
        if _plain(clause) in _plain(fix) and not any(
            _plain(clause) in _plain(x.get("核准", "")) for x in item["依据"].values()
        ):
            return True
    return False


def validate(reply, batch):
    if not isinstance(reply, dict) or set(reply) != set(batch):
        return "必须按所列镜号逐条返回，不能漏镜或多镜"
    for key, item in batch.items():
        row = reply[key]
        if not isinstance(row, list) or len(row) != 5 or not all(isinstance(s, str) for s in row):
            return f"{key} 必须为五个字符串的数组"
        status, ref, relation, reason, fix = [s.strip() for s in row]
        if status not in {"通过", "退回", "无断言", "缺证"}:
            return f"{key} 结论只能是通过、退回、无断言或缺证中的一个"
        length = len(_plain(reason))
        if length < 4:
            instruction = {
                "无断言": "说明本镜实际内容及为何没有新增事实断言，不得只写结论",
                "缺证": "指出本镜哪项具体断言缺少依据",
            }.get(status, "写明本镜具体关系与所引依据的对照结果")
            return f"{key} 判{status}，第四项理由仅{length}个有效字，须{instruction}，请写12到45字"
        if status in {"通过", "退回"}:
            if ref not in item["依据"] or len(relation) < 2:
                return f"{key} 须在本镜编号 {list(item['依据'])} 中选一个并写出具体关系"
        elif ref or relation:
            return f"{key} 无断言或缺证时编号和关系均留空"
        if status == "退回":
            if not 5 <= len(fix) <= LINE_MAX:
                return f"{key} 退回改写共{len(fix)}字，第五项必须是5到{LINE_MAX}字完整短句"
            if _plain(fix) == _plain(item["台词"]):
                return f"{key} 改写与原台词相同，须纠正关系，不能只改标点"
            if _retained_cause(item, reason, fix):
                return f"{key} 改写仍照搬原句中无据的因果推论，删去推论，保留直接可证的关系"
            if not re.search("[一-鿿]", fix) or re.search(r"[\r\n{}\[\]]|[A-Za-z]+\d+", fix):
                return f"{key} 第五项只填能直接朗读的中文短句，不含编号或格式标记"
            if item.get("数量预警") and count_risks(
                fix, "。".join(f.get("核准", "") for f in item["依据"].values())
            ):
                return f"{key} 改写仍含缺乏依据的计数，须重新核对数量与对象"
        if status != "退回" and fix:
            return f"{key} 只有退回需要给出改写"
        if status in {"通过", "无断言"} and item.get("数量预警"):
            return f"{key} 数量预警未解，退回并改写为有直接依据的表述，不能直接放行"
    return ""


def _recheck_performance(key, item, pack, agent):
    """没有引证的表演无从认证为史实。单独复查台词及画面是否暗含未经支持的主张。"""
    policy = (
        "你是独立的演绎边界审查员。只判本镜，前后句只作消歧。此镜无证据编号，禁止借用邻镜或常识。"
        "逐字复制本镜全部台词。分别审查对白的字面及言外之意、画面与手上动作。"
        "通用动作和道具、个人感觉与虚构的即时商量可以没有事实断言。"
        "断言年代、亲属或历史身份、原文、数量、工艺、结构、事件因果、是否送达、角色真实决定或命运，"
        "包括把猜想拍成已经发生的结果、用动作否定事实，均判缺证。疑问句的预设也须审查。"
        "任何不确定均判缺证。只输出JSON对象，结论只能填无断言或缺证。"
        '{"结论":"…","原句":"整句含标点","台词核对":"具体说明该句含义及判断","画面核对":"说明具体动作和判断"}'
        "两个核对各写10到70字。有一处越界就判缺证。"
    )
    data = {"文物": pack.get("title", ""), "边界": pack.get("limits", []), "本镜": item, "镜号": key}
    for _ in range(2):
        reply = agent.ask("演绎边界审查员", policy, data, 620)
        if isinstance(reply, dict) and reply.get("原句") == item["台词"]:
            status = reply.get("结论")
            words, image = (reply.get(k) for k in ("台词核对", "画面核对"))
            if status in ("无断言", "缺证") and all(
                isinstance(x, str) and 8 <= len(_plain(x)) <= 120 for x in (words, image)
            ):
                if status == "无断言" and any(
                    re.search("缺证|越界史实|缺乏依据|与史实冲突|没有依据|应退回", x)
                    for x in (words, image)
                ):
                    data["补审要求"] = "结论与理由矛盾。存在越界或缺证时使用缺证。"
                    continue
                return {key: [status, "", "", f"演绎复核　{words} / {image}", ""]}
        data["补审要求"] = "原句必须逐字一致，两个核对分别写明本镜内容和具体理由。"
    raise Blocked(f"第{key}镜演绎边界复核未通过格式与原句校验，停止制作。")


def _reports(batch, pack, agent, previous):
    """保留逐项合规的结果。漏项、无效改写和格式错误只补审原镜号。"""

    def ask(items, feedback="", last=None, rejection=None):
        data = {
            "对象": pack.get("title", ""),
            "边界": pack.get("limits", []),
            "镜头": items,
            "本轮镜号": list(items),
            "补审原因": feedback,
        }
        if feedback:
            data["上轮有误项（非证据）"] = (
                [str(s)[:100] for s in last[:5]] if isinstance(last, list) else str(last)[:380]
            )
            data["已确认退回"] = bool(rejection)
            data["必须返回的键"] = next(iter(items))
            if rejection:
                data["须纠正的退回项"] = rejection
                data["改写要求"] = (
                    "保留原编号。第五项填一句可直接使用的新台词，"
                    "依据原编号事实替换无据的部分，不要复述原句或只改标点。"
                )
                if rejection["画面争议"]:
                    data["改写要求"] += "仍须反馈画面争议，第四项以【画面】开头。"
        return agent.ask("事实关系复核员", POLICY + (RETRY_POLICY if feedback else ""), data, 2100)

    reply = ask(batch)
    # 不接纳带有未知镜号的批次，防止整体错位；只漏项时保留可定位的合规行。
    aligned = isinstance(reply, dict) and not set(reply).difference(batch)
    results = {}
    for key, item in batch.items():
        single = {key: item}
        current = {key: reply[key]} if aligned and key in reply else {}
        rejection = None
        for attempt in range(3):
            row = current.get(key) if isinstance(current, dict) else None
            if (
                item.get("固定片尾逐字段一致")
                and not rejection
                and isinstance(current, dict)
                and set(current) == {key}
                and isinstance(row, list)
                and len(row) == 5
                and all(isinstance(s, str) for s in row)
                and [s.strip() for s in row[:3]] == ["无断言", "", ""]
                and not row[4].strip()
                and _plain(row[3])
                in {"", "无", "无断言", "无主张", "原题签", "题签", "题名", "一致", "相符"}
            ):
                row = [*row[:3], _CREDIT_REASON, ""]
                current = {key: row}
                agent.log(
                    "review", f"第{key}镜模型已判无断言，程序逐字核对完整题签并记录固定片尾比对结果"
                )
            error = validate(current, single)
            if not error and row[0].strip() == "退回" and _plain(row[4]) in previous[key]:
                error = f"{key} 多轮修订中该替换句已在相同条件下被退回，请换成由原编号直接支持的说法"
            if not error and rejection and row[0].strip() != "缺证":
                if row[0].strip() != "退回":
                    error = f"{key} 已有明确退回意见，必须纠正该关系或指出缺证，不能改判放行"
                elif row[1].strip() != rejection["编号"]:
                    error = f"{key} 补审不得改换退回项的编号"
                elif rejection["画面争议"] and not _visual_error(row[3].strip()):
                    error = f"{key} 原退回涉及画面，理由须以【画面】开头并同时指出画面错误"
            if not error:
                results[key] = row
                break
            if (
                attempt == 2 and item.get("交表演编剧返修") and rejection
                and isinstance(row, list) and len(row) == 5
                and all(isinstance(x, str) for x in row)
                and row[0].strip() == "退回"
                and row[1].strip() == rejection["编号"]
                and len(row[2].strip()) >= 2 and len(_plain(row[3])) >= 4
                and _plain(row[4]) == _plain(item["台词"])
                and (not rejection["画面争议"] or _visual_error(row[3].strip()))
            ):
                # 审核员已识别错误却给不出改写时，保留退回而非尝试认定通过。
                # 只允许有独立表演返修和下一轮完整史审的演员镜头。无效替换句不得下发给演员。
                results[key]=[*row[:4], ""]
                agent.log("review", f"第{key}镜仍退回 · 审核员的建议重复原句，转给表演编剧，须重新史审")
                break
            if attempt == 2:
                raise Blocked("事实关系复核未完成，停止制作。" + error)
            if (
                not rejection
                and isinstance(row, list)
                and len(row) >= 3
                and all(isinstance(s, str) for s in row[:3])
                and row[0].strip() == "退回"
                and row[1].strip() in item["依据"]
                and len(row[2].strip()) >= 2
            ):
                reason = str(row[3]).strip()[:120] if len(row) >= 4 else ""
                rejection = {
                    "编号": row[1].strip(),
                    "关系": row[2][:100],
                    "理由": reason,
                    "画面争议": _visual_error(reason),
                }
            agent.log("review", f"单独补审第{key}镜 · " + error)
            if (
                not rejection
                and not item["依据"]
                and item.get("类别") == "演绎"
                and item.get("台词")
                and not item.get("字卡")
                and not item.get("数量预警")
                and isinstance(row, list)
                and len(row) == 5
                and isinstance(row[0], str)
                and row[0].strip() == "通过"
            ):
                current = _recheck_performance(key, item, pack, agent)
                continue
            current = ask(single, error, row, rejection)
    return results


def _visual_fix(key, item, reason, line, ref, pack, agent):
    """只给总审返回画面候选，不写入原稿、不代替下一轮复核。"""
    data = {
        "对象": pack.get("title", ""),
        "边界": pack.get("limits", []),
        "镜号": key,
        "本镜": item,
        "须保留编号": ref,
        "退回原因": reason,
        "拟改台词": line,
    }
    policy = (
        "本镜已因事实关系退回。同步纠正画面和动作中被指出的具体问题，按拟改台词重新安排观察。"
        "保留有据细节、原有景别、关键动作和叙事功能，不得转成人脸、空镜或只拍环境回避问题。"
        "只用本镜依据，禁止增加不可证实的构造、开孔、因果或人物结局。不得把示意当成原件。"
        '仅输出 {"编号":"须保留编号原值","画面":"修正后完整构图","动作":"修正后的连续动作和停点"}。'
        "画面和动作各写6到220字，不含编号和修改说明。"
    )
    for _ in range(3):
        patch = agent.ask("事实画面修订员", policy, data, 720)
        if isinstance(patch, dict) and patch.get("编号") == ref:
            fields = [patch.get(k) for k in ("画面", "动作")]
            if all(
                isinstance(v, str)
                and 6 <= len(v.strip()) <= 220
                and re.search("[一-鿿]", v)
                and not re.search(r"[\r\n{}\[\]]|[A-Za-z]+\d+", v)
                for v in fields
            ):
                frame, action = [v.strip() for v in fields]
                if _plain(frame + action) != _plain(item["画面"] + item["动作"]):
                    return {"frame": frame, "action": action}
        data["修正要求"] = f"保留编号{ref}，给出实际纠错后的画面与动作，每项6到220字，不能照抄原稿。"
    raise Blocked(f"第{key}镜事实画面修正未完成。" + reason[:90])


def review(shots, pack, agent, indices):
    approved = {
        x["id"]: {"核准": x["claim"], "原句": x.get("quote") or x.get("excerpt") or ""}
        for x in pack["approved"]
    }
    checks, issues = [], []
    inputs = {}
    # 只用旧记录拦截修订稿回到已退回的句子。不得把历史结论作为本轮证据或跳过独立核验。
    failed = getattr(agent, "__dict__", {}).setdefault("_relation_failures", {})
    previous = {}
    for i in indices:
        if not isinstance(i, int) or not 1 <= i <= len(shots) or str(i) in inputs:
            raise Blocked(f"事实关系复核的镜号重复或越界：{i}")
        shot = shots[i - 1]
        if set(shot["evidence"]) - approved.keys():
            raise Blocked(f"第{i}镜引用了未经核准的编号，不能进行事实关系复核")
        facts = {k: approved[k] for k in shot["evidence"]}
        line = " ".join(x["text"] for x in shot["lines"]).strip()
        caption = shot.get("caption", "").strip()
        if not line and not caption:
            continue
        item = {
            "类别": shot["kind"],
            "台词": line,
            "字卡": caption,
            "依据": facts,
            "说话人": [x.get("speaker", "") for x in shot["lines"]],
            "画面": shot.get("frame", ""),
            "动作": shot.get("action", ""),
        }
        if not line and shot.get("visual") == "credit" and caption == pack.get("title"):
            item["馆藏原题签"] = True
            if shot == {**_CREDIT, "caption": caption}:
                item["固定片尾逐字段一致"] = True
        if (shot.get("actor") and shot.get("act") and shot.get("beats")
            and shot.get("visual")=="h3" and shot.get("kind")=="演绎"
            and not any(shot.get(k) for k in ("plate", "lock", "key_action", "asset"))):
            item["交表演编剧返修"]=True
        if line and i > 1:
            item["前句"] = " ".join(x["text"] for x in shots[i - 2]["lines"])
        if line and i < len(shots):
            item["后句"] = " ".join(x["text"] for x in shots[i]["lines"])
        if shot["kind"] == "史实":
            risks = count_risks(line + " " + caption, "。".join(f["核准"] for f in facts.values()))
            if risks:
                item["数量预警"] = risks
        context = json.dumps(
            [
                getattr(agent, "current", None),
                pack.get("title"),
                pack.get("limits"),
                i,
                {k: v for k, v in item.items() if k not in {"台词", "数量预警"}},
            ],
            ensure_ascii=False,
        )
        previous[str(i)] = failed.setdefault(context, set())
        inputs[str(i)] = item
    batches = []
    for key, item in inputs.items():
        # 纯字卡不和对白放进同一份提示，避免把上一镜的历史陈述算进题签。
        if (
            not batches
            or len(batches[-1]) == 5
            or not item["台词"]
            or not next(iter(batches[-1].values()))["台词"]
        ):
            batches.append({})
        batches[-1][key] = item
    for batch in batches:
        reply = _reports(batch, pack, agent, previous)
        for key, item in batch.items():
            status, ref, relation, reason, fix = [s.strip() for s in reply[key]]
            checks.append(
                dict(
                    index=int(key),
                    status=status,
                    evidence=ref,
                    relation=relation,
                    anchor=item["依据"][ref]["核准"] if ref else "",
                    reason=reason,
                    line=item["台词"],
                    caption=item["字卡"],
                    frame=item["画面"],
                    action=item["动作"],
                    warnings=item.get("数量预警", []),
                    replacement=fix,
                )
            )
            if status in ("退回", "缺证"):
                previous[key].add(_plain(item["台词"]))
                issue = dict(index=int(key), reason="事实关系：" + reason, line=fix)
                if status=="退回" and not fix:
                    issue["must_rewrite"]=True
                    issue["anchor"]=ref
                    checks[-1]["next"]="史实修订编剧"
                shot = shots[int(key) - 1]
                # 微电影有独立的表演修订流程，固定素材也不能通过改写画面说明来替换。
                if (
                    status == "退回"
                    and _visual_error(reason)
                    and (item["画面"] or item["动作"])
                    and "beats" not in shot
                    and "asset" not in shot
                ):
                    patch = _visual_fix(key, item, reason, fix, ref, pack, agent)
                    issue.update(patch)
                    checks[-1]["visual_replacement"] = patch
                issues.append(issue)
    return checks, issues
