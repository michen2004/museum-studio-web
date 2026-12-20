"""只读导演分镜。以原计划帧为准，配音未定时给出预排，不发起渲染或外部请求。"""

import base64
import hashlib
import io
import itertools
import math
import re
import uuid
from difflib import SequenceMatcher
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import art
from .settings import load, save


def _tc(frame, fps):
    seconds, sub = divmod(frame, fps)
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}:{sub:02}"


def _issue(row, code, message, severity="blocking"):
    row["issues"].append(
        {"index": row.get("index", 0), "code": code, "severity": severity, "message": message}
    )


def _intervals(begin, end, weights):
    """累积取整，避免小数帧造成末拍越界。"""
    total = sum(weights)
    edge = begin
    running = 0
    for i, weight in enumerate(weights, 1):
        running += weight
        stop = max(edge + 1, min(end - len(weights) + i, begin + round((end - begin) * running / total)))
        yield edge, stop
        edge = stop


def _weight(text):
    # 只用于无音轨阶段估计对白位置，停顿不按汉字等长计算。
    return sum(1.35 if c in "……。！？" else 0.65 if c in "，、：；" else int(c.isalnum()) for c in text)


def _line_times(row, raw, fps):
    lines = [{"speaker": l.get("speaker", "旁白"), "text": l["text"], "tone": l.get("tone", "")} for l in raw]
    if not lines:
        return lines
    a, b = row["start"], row["end"]
    if len(lines) > b - a:
        _issue(row, "timing", "镜长不足以容纳全部台词。")
        return []
    if all("start" in l and "end" in l for l in raw):
        stamps = [(round(l["start"] * fps), round(l["end"] * fps)) for l in raw]
        # 普通剧本为镜内秒数，历史微电影的表演表含行号并使用全片秒数。
        for shift in (0, a) if "index" in raw[0] else (a, 0):
            if all(
                a <= lo + shift < hi + shift <= b and (i == 0 or lo >= stamps[i - 1][1])
                for i, (lo, hi) in enumerate(stamps)
            ):
                for line, (lo, hi) in zip(lines, stamps):
                    line.update(start=lo + shift, end=hi + shift, estimated=False)
                return lines
        _issue(row, "line_time", "原台词时间码越界或重叠。下列为临时预排，须回查音轨。")
    elif any("start" in l or "end" in l for l in raw):
        _issue(row, "partial_time", "部分台词没有完整时间码。按整镜预排，录音后复核。", "warning")
    elif len(lines)==1 and isinstance(raw[0].get("rehearsal"),dict):
        target=raw[0]["rehearsal"]
        lo,hi,rate=(target.get(k) for k in ("start","end","rate"))
        if (type(lo) is int and type(hi) is int and a<=lo<hi<=b and type(rate) in (int,float)
                and 0<rate<12):
            lines[0].update(start=lo,end=hi,rate=rate,estimated=True)
            return lines
        _issue(row,"timing","预计口播时间越界，须复查分镜帧码。")
    weights = [max(1, _weight(l["text"])) for l in lines]
    pace = 3.7 if re.search("慢|低|迟疑|克制|哽|轻声", row["emotion"]) else 4.35
    n = len(lines)
    pause = min(round(0.22 * fps), (b - a - n) // (n + 1))
    room = b - a - pause * (n + 1)
    length = min(room, max(n, round(sum(weights) * fps / pace)))
    lead = pause + round((room - length) * (0.32 if row["actor"] else 0.44))
    # 先做反应再开口。声音不越过已核准的镜头边界。
    for i, (line, (lo, hi)) in enumerate(zip(lines, _intervals(a + lead, a + lead + length, weights))):
        line.update(start=lo + i * pause, end=hi + i * pause, estimated=True)
    return lines


def _cue(row, target):
    for line in row["lines"]:
        text = line["text"]
        if target and target in text:
            delay = _weight(text[: text.index(target)]) / max(1, _weight(text))
            return min(line["end"] - 1, line["start"] + round((line["end"] - line["start"]) * delay))
    return None


def _lamp_subject(row, text):
    """先看本镜挂接的命题，再按口播选择图层。无关的画外提示不触发图层。"""
    claims = " ".join(f["claim"] for f in row["sources"])
    light = "灯罩" in claims and bool(re.search("亮度|明暗|照明", claims))
    dust = "右臂" in claims and "沉积" in claims
    form = "中空" in claims
    frame = row["frame"]
    # 日常类比与设问不得提前画成已复原的宫灯构造。
    if light and re.search("手挡|手遮|手掌|用手.{0,5}挡",text) and re.search("纸面|灯前|台灯",text):
        return "hand_shade", "纸面上的光", "手挡|手掌|纸面|挪开手", "台灯与手掌为日常类比，不推断文物机构"
    if dust and "体内" in text and re.search("右臂|宫女",frame) and not re.search("亮度|方向",text):
        return "path", "沿右臂进入体内", "灰尘|右臂|体内|沉积", "只标示可核对的去向，未复原内部构造"
    if (
        light
        and dust
        and re.search("问号|不画具体|问题|哪边|往哪里", text + frame)
        and re.search("光", text + frame)
        and "烟" in text + frame
    ):
        return "question", "光与烟", "光从哪边|光和烟|光|那个问题", "先定位问题，不在设问镜揭示路径"
    if light and re.search("纸片|张纸|纸挡", text + frame):
        if "灯罩" in text and "纸" not in text:
            return "compare_shade", "遮挡与灯罩", "光露出来的范围|灯罩", "左侧是生活类比，右侧仅定位灯罩"
        return "paper", "纸片遮挡", "纸挡住|亮处|纸移开", "纸片为日常类比，光照范围仅作演示"
    if light and "台灯" in text:
        return "desk", "台灯转向", "调向旁边|挡光|台灯", "日常类比，不代表宫灯的构造或光场"
    if light and "固定" in text and "灯罩" in text:
        return "variable", "观察变量", "活动灯罩|灯罩", "以灯身为参照，移动标记仅表示灯罩可调"
    if light and dust and "零件" in text and "右臂" in frame and "灯罩" in frame:
        return "locate_both", "全图定位", "零件", "轮廓只标示观察部位"
    if "铭文" in claims and re.search("铭文|得名|长信两个字", text):
        return "name", "铭文释读", "长信|铭文|得名", "现行字形释读，字形与所在位置均未复原"
    if re.search("出土|收藏|现藏|博物院", claims) and re.search("出土|现藏|博物院|收藏", text):
        return "record", "馆藏记录", r"\d{4}年|出土|博物院|现藏", "引自本镜核准资料，非展柜照片"
    if light and dust and re.search("光|照明|灯罩", text) and re.search("烟|右臂|灰尘", text):
        if re.search("接合处|罩沿", text):
            return "return", "回到罩沿", "接合处|罩沿", "沿用罩沿观察区，不能据此判断接合构造"
        if re.search("消烟|消除|除尽|净化", text):
            return (
                "summary",
                "两条路径的边界",
                "不是消烟|不等于消烟|消烟|消除",
                "青色路线只示去向，不能推算收集效率",
            )
        if re.search("移到|移向|视线", text):
            return "arm", "从灯罩到右臂", "右臂", "标记仅指示观察部位"
        if "亮度" in text and "沉积" in text:
            return "pair", "分别观察", "亮度|沉积", "以实物资料所述功能为限，不推算效果数值"
        return "dual", "调光与导烟", "灯罩|光|右臂", "金色示光向，青色示部分烟尘的可能路径"
    if form and re.search("中空|剖面|里面是空|跪坐|鎏金|鎏了金", text) and not re.search("沉积", text):
        if re.search("外形|跪坐|鎏金|鎏了金", text) and not re.search("灯罩边缘|接合处", text):
            return "shape", "外形与姿态", "鎏金|跪坐|持灯|鎏了金", "明暗与颜色只用于区分观察层次"
        if re.search("中空|剖面|里面是空", text):
            return "space", "内部空间", "内部中空|中空|剖面", "浅色只指示内部空间，不推断腔体形状"
    if dust and re.search("消烟|消除|除尽|净化|数字|算比例|收进多少", text):
        return (
            "limit",
            "证据的边界",
            "导烟|消烟|收进多少|算比例|数字|一部分灰尘",
            "沉积位置、数量与效率均未作测量",
        )
    if dust and re.search("烟|灰尘|右臂|沉积", text):
        if re.search("进入|沿|通过|沉积|烟尘", text):
            return "path", "烟尘去向", "灰尘|烟尘|沿着右臂|右臂|沉积", "路径只表示关联，未复原内部管道"
        if "顺着" in text and "灯身" in text:
            return "path", "局部路径", "顺着|灯身", "示意去向，不推断烟道截面"
        return "arm", "右臂定位", "右臂", "沿部位寻找路径，手臂姿态仅为示意"
    if light:
        if re.search("找一找|展柜前", text):
            return "locate", "灯罩定位", "活动部分|灯罩", "标记只用于辅助寻找，未复原展柜"
        if re.search("接合处|罩沿|灯罩边缘", text):
            return "edge", "罩沿定位", "接合处|罩沿", "只标示观察区，不能据此判断接合构造"
        brightness = re.search("亮度|明暗|遮挡", text)
        direction = re.search("照明方向|朝向|方向", text)
        if brightness and (not direction or "亮和暗" in text):
            return "brightness", "亮度对照", "遮挡范围|亮度|明暗|亮和暗", "深浅只示亮暗变化，无法作照度测量"
        if direction and not brightness:
            return "direction", "照明方向", "朝向|照明方向|方向", "扇形只标方向，不代表开口角度或实际光场"
        if re.search("固定|能不能动|位置|并置", text):
            return "variable", "观察变量", "活动灯罩|灯罩位置|灯罩", "以灯身为参照，移动标记仅表示灯罩可调"
        return "light", "灯罩调光", "调光|灯罩|光|照明", "光束只作定性示意"
    return "general", "观察范围", "", "只有本镜核准的资料可作依据"


_TERMS = {
    "lamp": "接合处|罩沿|灯罩边缘|开口朝向|燃烧|右臂|内部中空|中空|进入体内|沉积|宫女|持灯|灯罩|灯身|体内|调光|导烟|消烟|方向|光束|烟尘",
    "bridge": "小拱|主拱|拱券|敞肩|跨度|开口|孔洞|桥面|拱背|水位|水面|自重|通道|重量|左右|并列|纵向|横向|两端|填实|李春|俯视|保护单位",
    "jar": "双耳|耳朵|小耳|颈部|罐口|罐肩|口沿|肩部|腹部|圈纹|交叉|线条|色块|红褐色|纹样|视角|倾角|正面|背面|椭圆|圆形|正交投影|投影|宽度|高度|余弦|六十度|归零|平板|马家窑文化",
}


def _preset(row, kind, mode, text):
    # 针对按顺序轮选的通用模板。仅在本镜已有相应依据且口播指向明确时调整预览。
    supported = set(row["evidence"])
    if kind == "jar":
        if mode in ("neck", "ears") and "J1" in supported:
            if re.search("耳", text):
                return "ears", "小耳|双耳|耳朵"
            if re.search("罐口|颈|口沿", text):
                return "neck", "罐口|口沿|颈部"
        if mode in ("lines", "gaze", "hero", "palette") and "J2" in supported:
            if re.search("红褐|颜色|色块", text):
                return "palette", "红褐色|颜色|色块"
            if "交叉" in text:
                return "lines", "交叉"
            if re.search("左边.*右边|两处.*倾", text):
                return "gaze", "左边|右边"
        if "J6" in supported and mode in ("plane", "tilt", "rewind", "cos", "sixty", "front"):
            for target, term in (
                ("sixty", "六十度"),
                ("cos", "余弦"),
                ("rewind", "归零"),
                ("front", "正交投影"),
            ):
                if term in text:
                    return target, term
        return mode, ""
    if "B4" in supported and mode in ("mass", "flow", "compare", "load", "low", "rise", "remove", "fill"):
        for target, pattern in (
            ("remove", "撤掉|撤去"),
            ("low", "水还低|低水位"),
            ("rise", "下沿|水位上升"),
            ("compare", "同样的高度|同一水位|同一条水线"),
            ("flow", "水通过|水路|过水|高水位"),
            ("load", "自重"),
            ("mass", "填进去|重量"),
            ("fill", "填实"),
        ):
            if re.search(pattern, text):
                return target, pattern
    if "B2" in supported and mode in ("span", "shoulder", "count", "rhythm"):
        for target, pattern in (
            ("count", "左边两个|两边各|各有两个"),
            ("rhythm", "长弧|短弧|呼应"),
            ("shoulder", "拱背|桥肩"),
            ("span", "一岸|跨度"),
        ):
            if re.search(pattern, text):
                return target, pattern
    return mode, ""


def _diagram_cues(row, s, fps):
    """只标出在本句里真实出现的词与预估入点，所有时间均为全局帧。"""
    kind = "lamp" if s.get("motif") == "lamp" else s.get("visual")
    if kind not in _TERMS:
        return
    text = " ".join(l["text"] for l in row["lines"])
    if kind == "lamp":
        mode, title, pattern, limit = _lamp_subject(row, text)
    elif kind == "jar" and s.get("illustration") == "source-v1":
        from .explain import jar_mode
        mode, pattern = jar_mode(row["evidence"], text)
        title = row["label"]
        limit = ("仅作资料对照，不能用于本件鉴定" if mode == "comparison"
                 else "基于所附照片或投影示意，不据此鉴定实物")
    else:
        mode, pattern = _preset(row, kind, s.get("motif", ""), text)
        title = row["label"]
        limit = "基于所附照片或投影示意，不据此鉴定实物" if kind == "jar" else "构造示意，未作实测"
    tokens = re.finditer(pattern + "|" + _TERMS[kind] if pattern else _TERMS[kind], text)
    anchors = []
    for word in dict.fromkeys(t[0] for t in tokens):
        frame = _cue(row, word)
        if frame is not None:
            anchors.append({"word": word, "frame": frame, "timecode": _tc(frame, fps)})
    if anchors:
        main = next((a for a in anchors if pattern and re.search(pattern, a["word"])), anchors[0])
        row["focus"], row["focus_frame"] = main["word"], main["frame"]
    row["diagram"] = {"kind": kind, "mode": mode, "title": title, "limit": limit, "anchors": anchors}
    if kind != "lamp" and mode != s.get("motif"):
        row["diagram"]["planned_mode"] = s.get("motif", "")
        _issue(row, "framing", "原图解模板与口播侧重不同。预览按口播选图，拍摄前请核对原计划。", "warning")


def _key(text, phrases):
    """在台词中定位实际出现的词。机位描述、图号和拟写标签不能充当口播原词。"""
    chunks = re.findall(r"[\w·]+", text)
    words = []
    for n, phrase in enumerate(phrases):
        for chunk in chunks:
            hit = SequenceMatcher(None, chunk, phrase, autojunk=False).find_longest_match()
            word = chunk[hit.a : hit.a + hit.size].strip("的是在可")
            if len(word) >= 2 and word not in (
                "这个",
                "他们",
                "什么",
                "那么",
                "我们",
                "这件",
                "可以",
                "跟着",
                "先看",
                "把它",
                "两个问题",
            ):
                words.append((min(12, len(word)), -n, word))
    if words:
        return max(words)[2][:12]
    return (max(chunks, key=len, default=""))[:10]


def _beats(row, s, fps):
    """调度三段起承落。优先尊重导演已写的表演细节，保留实物动作的顺序。"""
    a, b = row["start"], row["end"]
    anchor = row["focus_frame"]
    beats = [v for v in s.get("beats", []) if isinstance(v, str) and v]
    if not beats:
        if row["role"] == "图版":
            beats = ["全幅定位，保留图号与来源", row["action"], "停在目标部位，留出辨认时间"]
        elif row["role"] == "图解":
            beats = ["给出轮廓与参照线", row["action"], "保持原比例，留读图时间"]
        elif row["role"] == "人物":
            beats = ["视线先到位，接住上镜尾音", row["action"], "台词结束后再收表情，不抢下一句"]
        else:
            beats = [p.strip() for p in re.split("。", row["action"]) if p.strip()] or [row["focus"]]
    beats = beats[: b - a]
    if len(beats) == 3:
        first, last = row["lines"][0] if row["lines"] else {}, row["lines"][-1] if row["lines"] else {}
        # 说到某个词才落到动作上。避免在空白前摇或下一镜才完成动作。
        pivot = anchor if anchor is not None else first.get("start", a) + row["frames"] * 0.18
        f = min(0.52, max(0.14, (pivot - a) / row["frames"]))
        g = max(0.68, min(0.90, (last.get("end", b) - a) / row["frames"]))
        if row.get("plate") == "meet":
            f, g = 0.07, 0.72  # 与 cinema.plate.pose 保持相同的起合、贴合节点
        weights = [f, g - f, 1 - g]
    else:
        weights = [max(4, len(v)) for v in beats]
    return [{"start": lo, "end": hi, "text": v} for v, (lo, hi) in zip(beats, _intervals(a, b, weights))]


def _people(s):
    if s.get("actor"):
        return [s["actor"]]
    if (
        "actor" in s
        or str(s.get("visual")).lower() != "h3"
        or re.search(
            "无人|空镜|空包厢|只拍|无人物|画外音|只有手|手部特写|只有双手|手枪静止",
            s.get("frame", "") + s.get("action", ""),
        )
    ):
        return []
    return list(
        dict.fromkeys(
            l["speaker"]
            for l in s.get("lines", [])
            if l.get("speaker") not in (None, "", "旁白", "画外音") and l.get("visible", True)
        )
    )


# 动词必须与物件相连，不能把“握住对方的手”或“看向虎符”判成验合。
_OBJECT = r"木牍|竹简|纸条|布匹|衣料|麻绳|麻线|毛笔|笔尖|票根|戏票|旧票|墨迹|墨面|笔毫|笔杆|信封|封泥|物证|两半|灯罩|右半|左半|接缝|器物|拓片|案卷|尺子|木尺|陶罐|陶坯|虎符|文物|箱盖|匣盖"
_TOUCH = r"合拢|合上|接合|对准|拼合|按住|按下|靠拢|合在一起|压进|戳向|压住|摆在|分开|点一下|调节|转动|送至|打开|展开|举起|写下|写完|递给|拿起|落笔|点住|举在|摩挲|托起|递出|推向|平放|捆|穿入|拨动|拉开|放下"
_CONTACT = re.compile(
    rf"(?:{_TOUCH})[^。！？，,；]{{0,10}}?(?:{_OBJECT})|(?:{_OBJECT})[^。！？，,；]{{0,10}}?(?:{_TOUCH})"
)
_FACE_ONLY = re.compile(
    "只拍.{0,5}(?:脸|眼|面部)|只见.{0,4}(?:脸|眼|眉)|大头特写|不展示道具|面部大?特写|脸部大?特写|人脸特写|双手不入画"
)
_SCALE = re.compile("大特写|全景|中远景|远景|中近景|中景|近景|特写|微距|半身|胸像|双人")


def _scene(s):
    motif = s.get("motif", "")
    if motif == "dialogue":
        return s.get("frame", "").split("，")[0]
    if re.search("[一-鿿]", motif):
        return re.split(r"[，、。 ·/]", motif)[0]
    return ""


def _eyeline(row):
    bits = [
        s.strip()
        for s in re.split("[，。；]", row["action"])
        if 1 < len(s.strip()) < 32 and re.search("眼|视线|看|垂眸|盯|望|抬头|低头|注视|眨|瞥", s)
    ]
    if not bits:
        return ""
    return " → ".join(dict.fromkeys([bits[0], bits[-1]]))


def _staging(row, s, people, sides, previous):
    frame = row["frame"]
    locked = row["plate"]
    role = row["role"]
    axis = "沿用原图方向，不镜像"
    base = s.get("camera", "")
    view = (s.get("match") or {}).get("layout") or s.get("view")
    scale = _SCALE.search(base + " " + frame)
    change = bool(
        previous
        and row["scene"]
        and previous["scene"]
        and row["scene"] not in previous["scene"]
        and previous["scene"] not in row["scene"]
        and role in ("人物", "情境")
        and previous["role"] in ("人物", "情境")
    )
    if role == "实物动作":
        size = "实物微距"
        axis = "锁定原照接缝，保留动作前后的相对位置"
        note = "全程保留操作部位，不允许切走或以表情代替"
    elif role == "人物":
        who = people[0]
        gaze = re.search(r"(?:视线|目光|眼神|看|侧|面)(?:转)?[朝向](?:画框?|屏幕)?([左右])", frame)
        position = re.search(rf"{re.escape(who)}(?:位于|在|居|站在)(?:画面?|屏幕)([左右])", frame)
        declared = (s.get("axis") or {}).get("screen") if isinstance(s.get("axis"), dict) else None
        if declared in ("左", "右") or position or gaze:
            # 已有明确的构图指令优先，勿把“光从左边照入”“右手”误当作站位。
            if declared in ("左", "右"):
                side = int(declared == "右")
                if position and position[1] != declared:
                    _issue(row, "axis", "起幅站位与轴线表不一致，预览按轴线表排演。", "warning")
            else:
                side = int(position[1] == "右") if position else int(gaze[1] == "左")
            if not change and who in sides and sides[who] != side:
                _issue(row, "axis", "原取景改变了人物的画面方向，核对是否有越轴过渡。", "warning")
            sides[who] = side
        elif who not in sides:
            sides[who] = 1 - previous["side"] if previous and previous.get("actor") else len(sides) % 2
        side = sides[who]
        row["side"] = side
        row["lens"] = scale[0] if scale else ""
        axis = ("画左，向右" if side == 0 else "画右，向左") + "留视线空间"
        if len(people) > 1:
            sides.setdefault(people[1], 1 - side)
            axis = who + "在" + ("左" if side == 0 else "右") + "，" + people[1] + "在对面，正反打同侧"
        if row["contact"]:
            size = "手物同框"
            note = "把操作点留在画内，保留起手、接触和松手"
        elif scale:
            size = scale[0]
            note = "保持眼睛与口部可见，反打在同一侧"
        elif len(people) > 1:
            size, note = "双人中景", "先交代站位，再由目光带出说话人"
        else:
            size = "中景" if not previous or previous["size"] == "近景" else "近景"
            note = "留住说完后的反应" if size == "近景" else "给肩线和身体转向留余量"
    elif role == "图版":
        size = view or "实物全貌"
        note = (
            "框选后保持全器与局部同时可见"
            if (s.get("match") or {}).get("box")
            else "来源标注固定，保留原始比例"
        )
    elif role == "图解":
        size = scale[0] if scale else "结构示意"
        axis = "固定参照系，图示不作测量依据"
        note = "仅在对应台词处强调该项变化"
    elif role == "片尾":
        size, axis, note = "题卡", "居中", "留足读字时间"
    else:
        size = scale[0] if scale else "环境空镜"
        axis = "维持上镜方向" if previous else "先交代空间"
        note = "保持动作部位在画内" if row["contact"] else "道具只作位置示意"
    row.update(size=size, camera=base or size, axis=axis, framing=note)
    if not previous:
        transition = "起幅定场，先交代观察点"
    elif role == "片尾":
        transition = "留上镜尾音，题卡静止"
    elif change:
        transition = "场景切至" + row["scene"] + "，先交代空间再落到动作"
    elif locked or row["contact"]:
        transition = "动作前切入，至完成后再切"
    elif previous["role"] == "实物动作" and row["actor"]:
        transition = "实物动作落定后切回人物，承接视线"
    elif row["actor"] and previous["actor"] and row["actor"] != previous["actor"]:
        transition = "对话反打，接对方尾音" if row["side"] != previous["side"] else "切换场景，重新交代站位"
    elif set(previous["evidence"]) & set(row["evidence"]):
        transition = "沿共用依据切换观察点"
    elif role == "图版":
        transition = "随旁白换图，图号与来源同时更新"
    elif role == "图解":
        transition = "保持参照线，切换说明层"
    else:
        transition = "落点直切，留环境底声"
    row["transition"] = transition


def _row(s, index, facts, sides, previous, fps):
    people = _people(s)
    plate = s.get("plate", "")
    motif = s.get("motif", "")
    visual = str(s.get("visual", "")).lower()
    match = s.get("match") or {}
    a, b = s["start"], s["end"]
    if visual == "credit" or motif == "credit":
        role = "片尾"
    elif plate or visual == "plate":
        role = "实物动作"
    elif match or motif == "collection":
        role = "图版"
    elif visual in ("diagram", "bridge", "jar") or motif == "lamp":
        role = "图解"
    elif people:
        role = "人物"
    elif visual == "h3":
        role = "情境"
    else:
        role = "档案"
    refs = list(s.get("evidence", []))
    lines = s.get("lines", [])
    label = s.get("label", "") or f"镜头 {index}"
    action = s.get("action", "")
    frame = s.get("frame", "")
    row = {
        "index": index,
        "label": label,
        "role": role,
        "scene": _scene(s),
        "kind": s.get("kind", ""),
        "actor": people[0] if people else "",
        "people": people,
        "plate": plate,
        "start": a,
        "end": b,
        "frames": b - a,
        "timecode": _tc(a, fps) + " – " + _tc(b, fps),
        "emotion": s.get("emotion") or (lines[0].get("tone", "") if lines else ""),
        "frame": frame,
        "action": action,
        "sound": s.get("sound", ""),
        "evidence": refs,
        "issues": [],
        "sources": [
            {
                "id": i,
                "source": facts[i].get("source", ""),
                "claim": facts[i].get("claim", ""),
                "support": facts[i].get("support", ""),
            }
            for i in refs
            if i in facts
        ],
    }
    if (
        s.get("index", index) != index
        or b <= a
        or s.get("frames", b - a) != b - a
        or a != (previous["end"] if previous else 0)
    ):
        _issue(row, "timeline", "镜号、帧数或相邻镜时间不连续。请核查计划。")
    if not refs and row["kind"] in ("史实", "原理", "对照"):
        _issue(row, "evidence", "该镜陈述事实或原理，缺少核准编号。")
    from .binding import shot_notes
    for note in shot_notes(s, {f["id"]: f["claim"] for f in row["sources"]}):
        _issue(row, "body_action", note)
    if any(i not in facts for i in refs):
        _issue(row, "evidence", "存在未获准或暂缓的证据编号。")
    if any(item["support"] == "冲突" for item in row["sources"]):
        _issue(row, "conflict", "引用资料有交叉核验冲突，请回查证据原文。")
    if row["role"] == "实物动作" and (people or visual != "plate" or not plate):
        _issue(row, "substitution", "关键实物镜被替换或缺少动作标识。")
    # 以实际表演和机位共同判断，避免只凭镜头标题或台词臆造动作。
    key_action = s.get("required_action") or s.get("critical_action") or s.get("key_action")
    row["mandatory"] = bool(key_action)
    contact = _CONTACT.search(action)
    # 只按视觉动作归类，对剧情对白中的物件不强行绘图。
    if role in ("图版", "图解", "档案"):
        contact = None
    row["contact"] = bool(plate or key_action or contact)
    row["object"] = re.search(_OBJECT, contact[0])[0] if contact else ""
    row["gesture"] = re.search(_TOUCH, contact[0])[0] if contact else ""
    row["operation"] = contact[0] if contact else key_action if isinstance(key_action, str) else ""
    row["eyeline"] = _eyeline(row) if people else ""
    if row["contact"] and _FACE_ONLY.search(frame + s.get("camera", "")):
        _issue(row, "hidden_action", "关键操作与仅拍人脸的机位冲突。保留动作全程及物件。")
    if isinstance(key_action, str) and key_action not in action + frame:
        _issue(row, "missing_action", "计划中的指定动作未在画面或表演中定位。")
    if (
        s.get("actor")
        and lines
        and s["actor"] != lines[0].get("speaker", "旁白")
        and lines[0].get("visible", True)
    ):
        _issue(row, "speaker", "发言人与镜中人物不一致，请核对画外音标记。", "warning")
    if not action:
        _issue(row, "action", "动作说明缺失。", "warning")
    text = " ".join(l["text"] for l in lines)
    target = match.get("target", "")
    if match and (not target or target not in text):
        _issue(row, "phrase", "图版所指短语未在本镜原台词出现。")
    fid = match.get("fact")
    if (fid or match.get("claim")) and (
        fid not in refs or fid not in facts or match.get("claim") != facts[fid].get("claim")
    ):
        _issue(row, "caption", "图版的证据编号或文字与本镜核准依据不一致。")
    quotes = re.findall(r"[“「]([^”」]{1,16})[”」]", action)
    cue = (
        target
        or next((w for w in quotes if w in text and len(w) <= 12 and not re.search("[，。？！]", w)), "")
        or _key(text, [label, action] + [f["claim"] for f in row["sources"]])
    )
    row["focus"] = cue or label
    row["lines"] = _line_times(row, lines, fps) if b > a else []
    for line, source in zip(row["lines"], lines):
        line["offscreen"] = line["speaker"] not in people or source.get("visible") is False
    row["focus_frame"] = _cue(row, cue)
    if role == "图解":
        _diagram_cues(row, s, fps)
    row["sound_frame"] = a + round((b - a) * 0.72) if plate == "meet" else a
    row["sound_frame"] = max(a, min(b - 1, row["sound_frame"]))
    if plate == "meet" and row["lines"] and re.match("合上了|合好了|已经合", text):
        # 不让结果句早于贴合。保留原声轨时只提示，不改声轨。
        line = row["lines"][0]
        if line["estimated"] and len(row["lines"]) == 1:
            line["start"] = row["sound_frame"]
            line["end"] = b
            row["focus_frame"] = _cue(row, cue)
        elif line["start"] < row["sound_frame"]:
            _issue(row, "early_result", "对白在实物贴合前已说出结果。调后结果句并核查录音长度。", "warning")
    # 重音标记只来自终稿中真实出现的词。改稿后保留失配提示，不偷偷改写表演说明。
    row["emphasis"] = []
    for line in row["lines"]:
        marks = re.findall(r"[“「]([^”」]{1,15})[”」]([^，“「。；]*)", line["tone"])
        matched = []
        for word, hint in marks:
            frame = _cue({"lines": [line]}, word)
            if frame is not None:
                matched.append({"word": word, "hint": hint, "frame": frame})
        if marks and not matched and re.search("重读|重音|轻读|轻声|稍重|放轻|稍慢", line["tone"]):
            _issue(row, "tone", "表演提示中的引词与终稿不符，重写配音提示后再试音。", "warning")
            if role == "人物" and not any(q in text for q in quotes):
                clause = next(iter(re.findall(r"[\w·]{2,8}(?=[，。？！]|$)", line["text"])), "")
                if clause:
                    row["focus"], row["focus_frame"] = clause, _cue(row, clause)
        row["emphasis"].extend(matched)
    if role == "人物" and row["emphasis"] and not any(q in text for q in quotes):
        main = max(
            row["emphasis"],
            key=lambda m: (bool(re.search("重读|重音|稍重|停顿|一字一顿", m["hint"])), len(m["word"])),
        )
        row["focus"], row["focus_frame"] = main["word"], main["frame"]
    row["beats"] = _beats(row, s, fps) if b > a else []
    if any(sum(c.isalnum() for c in l["text"]) * fps > 5.75 * (l["end"] - l["start"]) for l in row["lines"]):
        _issue(row, "pace", "预计或标注语速高于 5.75 字/秒，宜缩句或延长有效口播。", "warning")
    if (
        row["lines"]
        and role in ("图版", "图解", "档案")
        and max(row["lines"][0]["start"] - a, b - row["lines"][-1]["end"]) > 2.5 * fps
    ):
        _issue(row, "pause", "单镜旁白前后留白超过 2.5 秒，复核读图时间。", "warning")
    _staging(row, s, people, sides, previous)
    return row


def _story_map(book, direction, facts):
    """把推荐结果连到原剧本，未在镜头中挂接的证据绝不自动补上。"""
    chosen = direction.get("selected_topic") or {}
    by_id = {
        fid: [r["index"] for r in book["shots"] if fid in r["evidence"]]
        for fid in dict.fromkeys(chosen.get("evidence", []))
    }
    if any(i not in facts for i in by_id):
        _issue(book, "topic_source", "选题依据与当前核准资料不一致，请重新核对选题。")
    if by_id and not all(by_id.values()):
        _issue(book, "topic_coverage", "部分选题依据未挂接镜头。复核剧本是否回答了原问题。", "warning")
    book["direction"] = {k: direction[k] for k in ("angle", "style", "lens", "depth") if direction.get(k)}
    if direction.get("lens")=="参数实验" and direction.get("style")=="档案纪实":
        from .approach import route
        book["direction"]["lens"]=route(direction["style"],direction.get("angle"),direction.get("intent",""))[0]
    book["topic_id"] = chosen.get("topic_id", "")
    book["topic_shots"] = by_id


def _answers(book, folder):
    """只附上与本次原问、镜号和实际挂接编号一致的已通过终审。"""
    path = folder / "answer-audit.json"
    try:
        if not path.is_file() or path.is_symlink() or path.resolve().parent != folder:
            return []
        audit = load(path)
        if (
            not isinstance(audit, dict)
            or audit.get("passed") is not True
            or audit.get("issues")
            or not book["intent"]
            or audit.get("question") != book["intent"]
            or not isinstance(audit.get("answers"), list)
        ):
            return []
        from .reading_notes import confirmed, transcript_key
        if "transcript" in audit and audit["transcript"]!=transcript_key(book["shots"]):
            return []
        results = []
        for item in audit["answers"]:
            if not isinstance(item, dict) or item.get("covered", True) is not True:
                return []
            if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("ask", "reason")):
                return []
            indices = item["shots"]
            if (
                not isinstance(indices, list)
                or not indices
                or any(type(i) is not int or not 1 <= i <= len(book["shots"]) for i in indices)
            ):
                return []
            if not confirmed(item,book["shots"]):
                return []
            results.append({key: item[key] for key in ("ask", "reason", "shots", "evidence")})
            if item.get("supporting_quotes"):
                results[-1]["supporting_quotes"]=item["supporting_quotes"]
        return results
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _audit(book, plan, pack):
    rows = book["shots"]
    if not rows or rows[-1]["end"] != round(book["duration"] * book["fps"]):
        _issue(book, "duration", "镜头总帧数与计划时长不一致。")
    if (plan.get("review") or {}).get("issues"):
        _issue(book, "review", "原剧本仍有未解决的审核项，不能据此拍摄。")
    if not plan.get("artifact_ref"):
        from .knowledge import subjects

        if pack.get("artifact_ref") or plan.get("cinema") and "tally" in subjects(pack.get("title", "")):
            _issue(book, "reference", "该主题的实物动作须绑定已校准原照，当前计划未绑定。")
    if plan.get("cinema") or plan.get("artifact_ref") or any(r["plate"] for r in rows):
        from .cinema import tally

        try:
            if (
                plan.get("artifact_ref")
                and pack.get("artifact_ref")
                and plan["artifact_ref"]["sha256"] != pack["artifact_ref"]["sha256"]
            ):
                raise ValueError
            tally.attest(plan)
            if any(r["plate"] for r in rows) and not plan.get("artifact_ref"):
                raise ValueError
        except (KeyError, TypeError, ValueError, OSError):
            _issue(book, "lock", "实物参考、动作次序或镜头锁校验失败。请退回原计划。")
    last_setup = None
    run = 0
    for i, row in enumerate(rows):
        setup = (row["actor"], row["size"], row["frame"])
        run = run + 1 if setup == last_setup else 1
        last_setup = setup
        if run == 3 and not row["contact"] and row["role"] != "片尾":
            _issue(row, "repetition", "连续三镜的取景指令相同，核对是否有新的观察点。", "warning")
        if i and all(
            r["lines"]
            and r["role"] in ("档案", "图解", "图版")
            and not any(e["code"] == "pause" for e in r["issues"])
            for r in rows[i - 1 : i + 1]
        ):
            gap = row["lines"][0]["start"] - rows[i - 1]["lines"][-1]["end"]
            if gap > 2.5 * book["fps"]:
                _issue(row, "cut_pause", "跨镜旁白留白超过 2.5 秒，复核切换处的读图时间。", "warning")


# 下列画框只表示相机内的位置、动作区与视线，不推断器物造型或角色长相。
_SAND = "#E6CE9F"
_TEAL = "#75D6C4"
_INK = "#142529"


def _fittext(d, xy, value, limit, color, size, anchor="lm"):
    text = str(value).replace("\n", " ")
    while art.font(size, "b").getlength(text) > limit and size > 15:
        size -= 1
    if art.font(size, "b").getlength(text) > limit:
        text = text[: max(3, limit // size - 1)] + "…"
    art.tx(d, *xy, text, size, color, "b", anchor)


_PROP = re.compile(
    r"木牍|牍面|牍角|木片|袖口|袖边|补丁|手腕|笔尖|笔杆|毛笔|小笔|绳结|案面|信封|纸条|票根|戏票|布匹|竹简|墨迹|衣领|信纸|封泥"
)
_GESTURE = re.compile(
    r"虚点|轻点|指向|压住|按住|按在|轻压|叩|托住|摩挲|攥|握|轻推|捏|悬|落下|点在|放下|抬手|手抬|掌心|收回|转向|执笔|执毛笔|递向|递出|拿起|松开|轻触|竖持|手持|手中|执小笔|下移|手指.*绕|手.*停在"
)
_EXPRESSION = re.compile(r"眉|嘴|唇|眼睑|眼眶|眼神|下颌|微笑|笑意|泪|轻叹|咬牙|喉结|眨眼")
_GAZE = re.compile("目光|视线|抬眼|垂目|垂眸|眼睛|抬头|看向|低头|直视|望向|盯|瞥|注视")


def _performance(row, cast):
    """仅提取现有动作与表情。没有明示动作的拍，不补写手中道具或画外细节。"""
    role = cast.get(row["actor"]) if isinstance(cast, dict) else None
    if not isinstance(role, dict):
        role = {}
    beats = row["beats"]
    actor = {"look": role.get("look", ""), "voice_note": role.get("voice_note", ""), "poses": []}
    gaze = expression = prop = grip = ""
    exterior = False
    outside = set()
    orientation = ""
    aliases = {
        "牍角": "木牍",
        "牍面": "木牍",
        "袖边": "袖口",
        "补丁": "袖口",
        "笔尖": "毛笔",
        "小笔": "毛笔",
        "笔杆": "毛笔",
    }
    hidden_hand = bool(re.search("手(?:在|持[^，。]{1,5}在)画外|手不入画|手部在画外", row["frame"]))
    for j, beat in enumerate(beats):
        text = beat["text"]
        parts = [s.strip() for s in re.split("[，。；]", text) if s.strip()]
        frame = [s.strip() for s in re.split("[，。；]", row["frame"]) if s.strip()] if j == 0 else []
        eyes = [s for s in parts if _GAZE.search(s)]
        if eyes:
            gaze = eyes[-1]
        elif frame:
            gaze = next((s for s in frame if _GAZE.search(s)), "")
        expr = [s for s in parts if _EXPRESSION.search(s)]
        if expr:
            expression = expr[-1]
        # 同一件道具在起幅明示为画外时，后续近景仍不绘制它，直到明确入画。
        for phrase in [*frame, *parts]:
            for word in _PROP.findall(phrase):
                key = aliases.get(word, word)
                if "画外" in phrase and not re.search("递向|朝向画外|移向自己|回到自己", phrase):
                    outside.add(key)
                if re.search("入画|移入画面", phrase) and "不入画" not in phrase:
                    outside.discard(key)
        moves = [
            s
            for s in parts
            if _GESTURE.search(s)
            and not _GAZE.search(s)
            and (_PROP.search(s) or re.search("手|指|掌|执笔|将笔|拇|轻叩|松开", s))
        ]

        def strongest(phrase):
            # 定格关键接触或位移，避免“抬起”抢掉“向下移到某一行”。
            if re.search("下移|执笔|将笔|笔尖.*落下|笔尖.*悬|掌心|转向灯|按在|按住|执毛笔", phrase):
                return 3
            if _PROP.search(phrase) or re.search("手中|托住|手持", phrase):
                return 2
            return 1

        setup = [
            s
            for s in frame
            if _PROP.search(s) and (_GESTURE.search(s) or re.search("手|画外|画面下|画面左下|画面右下", s))
        ]
        observations = [s for s in eyes if _PROP.search(s) and "画外" in s]
        lead = max(moves or setup or observations, key=strongest, default="")
        if lead:
            subject = _PROP.search(lead)
            before = prop
            if re.search("执笔|将笔(?!杆)", lead):
                prop = "毛笔"
            elif subject:
                prop = subject[0]
            if aliases.get(before, before) != aliases.get(prop, prop):
                orientation = ""
            exterior = aliases.get(prop, prop) in outside
            if re.search("执|捏|手持|手中|托住|竖持|握|攥|将笔.{0,5}收回", lead):
                grip = lead
        if re.search("松开|放下", text) and not re.search("仍执|仍握|握住", text):
            grip = ""
        gesture = lead if moves else grip
        if "笔尖朝上" in text:
            orientation = "朝上"
        elif "微转" in text or "微微转" in text:
            orientation = "转动"
        if not moves and not grip and j and re.search("松开|放下|收回", beats[j - 1]["text"]):
            gesture = ""
            if not exterior and not _PROP.search(text):
                prop = ""
        actor["poses"].append(
            {
                "frame": beat["start"],
                "text": text,
                "gaze": gaze,
                "expression": expression,
                "prop": prop,
                "offscreen": exterior,
                "gesture": gesture,
                "hand_out": hidden_hand,
                "orientation": orientation,
            }
        )
    row["performance"] = actor
    if any(p["offscreen"] and p["gesture"] for p in actor["poses"]):
        row["framing"] = "按原稿保留画外落点，核查实际操作是否可见"
        if row["size"] == "手物同框":
            row["size"] = row["lens"] or "人物近景"
        if row["contact"]:
            _issue(
                row,
                "offscreen",
                "操作涉及画外目标，未绘制画外物件。核查操作点能否看清。",
                "blocking" if row["mandatory"] else "warning",
            )


def _sound_cues(row):
    """环境音按镜首标记，明确的接触声就近对齐动作。均为预排，未读取音轨。"""
    cues = []
    for name in re.split("[，；。]", row["sound"]):
        name = name.strip()
        if not name:
            continue
        at = row["sound_frame"]
        if not row["plate"] and re.search("摩擦|细响|轻转|按住|轻触|叩|擦过|轻碰|闷响|松开|沙沙|落笔", name):
            keys = re.findall(r"笔尖|指尖|指腹|指|袖口|布|牍|木|笔|衣|手|腕|纸|绳结|案面", name)
            candidates = []
            for beat in row["beats"]:
                t = beat["text"]
                if not _GESTURE.search(t):
                    continue
                score = sum(k in t for k in keys)
                if re.search("衣|布|袖", name) and re.search("袖|补丁|布|攥|抬起", t):
                    score += 2
                if "松开" in name and "松开" in t:
                    score += 4
                if re.search("落笔|轻触|叩|按住", name) and re.search("落下|触|叩|按|压住", t):
                    score += 3
                if score:
                    candidates.append((score, -beat["start"]))
            if candidates:
                at = -max(candidates)[1]
        cues.append({"text": name, "frame": at, "estimated": True})
    row["sound_cues"] = sorted(cues, key=lambda v: v["frame"])


def _pose_overlay(d, x, sign, tx, ty, angle, pose):
    """平面排练标记。道具只表示手中位置和转向，无纹字、比例或器形复原。"""
    motion, prop, hidden = pose["gesture"], pose["prop"], pose["offscreen"]

    def point(u, v):
        return x + u * sign, v

    def path(points, color, width=4):
        art.line(d, [point(*p) for p in points], color, width)

    if pose["gaze"]:
        target = point(983 if hidden else 715, ty + round(965 * angle))
        art.arrow(d, tx, ty, *target, _TEAL)
        art.dot(d, *target, 10, _TEAL)
    if not (motion or prop):
        return
    ink = "#0F2628"
    ochre = "#E5BB80"
    zone = 737
    item = prop
    if hidden:
        zone = 975
    elif re.search("收回|胸前|攥|袖|腰", motion):
        zone = 452
    elif re.search("伸|递|前倾", motion):
        zone = 862
    if prop and not hidden:
        if prop in ("木牍", "牍面", "牍角", "木片", "竹简", "纸条", "票根", "戏票", "信纸", "信封"):
            # 空白占位框只表示位置，不出现未经核实的铭文或形制。
            tilt = 41 if pose["orientation"] == "转动" or "转" in motion else 0
            outline = [(zone - 75 + tilt, 486), (zone + 75 + tilt, 486), (zone + 75, 755), (zone - 75, 755)]
            d.polygon([point(*v) for v in outline], fill=ink)
            path(outline + [outline[0]], ochre, 6)
            if tilt:
                art.arrow(d, *point(zone, 455), *point(zone + 76, 455), ochre)
        elif prop in ("毛笔", "笔尖", "小笔", "笔杆"):
            down = 0 if "落下" in pose["text"] else 50
            up = pose["orientation"] == "朝上" or "朝上" in motion
            start, end = (
                ((zone - 140, 755), (zone, 471)) if up else ((zone - 130, 488 - down), (zone, 755 - down))
            )
            path([start, end], ochre, 14)
            art.dot(d, *point(*end), 9, ochre)
            if re.search("悬|落下|写", pose["text"]):
                path([(zone - 115, 758), (zone + 109, 758)], _SAND, 5)
        elif prop in ("袖口", "补丁", "袖边", "布匹"):
            path([(zone - 40, 739), (zone + 90, 564)], "#A69B82", 92)
            path([(zone - 3, 606), (zone + 88, 673)], ochre, 9)
        elif prop == "绳结":
            path([(zone - 54, 528), (zone + 57, 768)], ochre, 12)
            path([(zone + 59, 538), (zone - 55, 762)], ochre, 12)
        elif prop == "案面":
            path([(zone - 125, 659), (zone + 144, 659)], ochre, 9)
    if motion and not pose["hand_out"]:
        # 每一拍只标模拟手势，画外接触点留在画框之外。
        point_finger = bool(re.search("食指|手指|指向|点|叩", motion))
        opened = bool(re.search("掌心|摊开", motion))
        y = 705 if "落下" in motion else 579 if "抬" in motion else 649
        if "下移" in motion:
            y = 670
            art.arrow(d, *point(zone + 113, 512), *point(zone + 113, 696), ochre)
        if re.search("摩挲|反复", motion):
            a, b = point(zone - 51, 529), point(zone + 51, 529)
            art.arrow(d, *a, *b, ochre)
            art.arrow(d, *b, *a, ochre)
        hand = zone - (156 if point_finger or opened else 82)
        coords = [(218, 825), ((hand + 168) // 2, 782), (hand, y)]
        path(coords, ink, 107)
        path(coords, "#648783", 83)

        def stroke(points, width):
            path([(hand + u, y + v) for u, v in points], _SAND, width)

        stroke([(-5, 1), (38, -14), (65, -10)], 59)
        stroke([(28, -14), (53, -56), (84, -58)], 21)
        for j in range(4):
            length = 153 - 9 * j if opened or point_finger and j == 0 else 96 - j * 6
            rise = 18 if opened else 0
            stroke([(55, -30 + 14 * j), (length, -34 + 14 * j - rise)], 11)
        if hidden:
            art.arrow(d, *point(zone + 12, y), *point(1094, y), _SAND)
    if item:
        _fittext(d, point(739, 818), ("画外 · " if hidden else "位置 · ") + item, 514, _TEAL, 41, "mm")


def _portrait(row, fps):
    """将同一镜的起幅、动作与收幅并列，保持人物大小和左右轴线。"""
    from . import prop_blocking

    stages = row["performance"]["poses"]
    intro, action, end = stages[0], stages[len(stages) // 2], stages[-1]
    im = Image.new("RGB", (1600, 900), "#0B2023")
    draw = ImageDraw.Draw(im)

    def caption(x, y, text, width, size, color=_SAND, anchor="lm"):
        _fittext(draw, (x, y), text, width, color, size, anchor)

    lens = row.get("lens") or row["size"]
    caption(
        34,
        55,
        f"{row['index']:02}    {row['actor']}    /    {lens}    ·    "
        + ("画左" if row["side"] == 0 else "画右"),
        705,
        41,
        "#F7F2E6",
    )
    caption(1565, 54, "人物调度示意    /    青色线为视线", 792, 29, _TEAL, "rm")
    for n, (p, x, y, w, h, stage) in enumerate(
        (
            (intro, 1116, 115, 450, 253, "起幅"),
            (action, 32, 115, 1056, 594, "动作"),
            (end, 1116, 509, 450, 253, "收幅"),
        )
    ):
        board = prop_blocking.arrange(row, p)
        frame = _layout_image(row, p, board=board)
        im.paste(frame.resize((w, h), Image.Resampling.LANCZOS), (x, y))
        stamp = _tc(p["frame"], fps)
        caption(x, y + h + 42, stage + "   " + stamp, w, 34 if n == 1 else 29, _TEAL)
        phrase = (p["gesture"] or p["text"]) if n == 1 else (p["expression"] or p["gaze"] or p["text"])
        if n == 1 and board and board.hands:
            phrase = "　·　".join(h.text if h.side in h.text else h.side + " " + h.text for h in board.hands)
        caption(x, y + h + 92, phrase, w, 39 if n == 1 else 31, "#F5EFE3")
    caption(32, 860, row["emotion"] or row["focus"], 1025, 31)
    return im


def _layout_image(row, pose=None, *, board=None):
    from . import prop_blocking

    # 双倍绘制再采样，使小图中也能读出亮部轮廓与焦点框。
    w, h = 1600, 900
    im = Image.new("RGB", (w, h), _INK)
    d = ImageDraw.Draw(im)
    warn = any(v["severity"] == "blocking" for v in row["issues"])
    for y in range(h):
        t = y / h
        d.line((0, y, w, y), (36 - round(20 * t), 64 - round(29 * t), 69 - round(30 * t)))
    for x in [w // 3, 2 * w // 3]:
        d.line((x, 0, x, h), "#466367", 2)
    for y in [h // 3, h * 2 // 3]:
        d.line((0, y, w, y), "#466367", 2)
    for x, inc in ((46, 1), (w - 46, -1)):
        for y, step in ((45, 1), (h - 45, -1)):
            d.line((x + inc * 50, y, x, y, x, y + step * 38), "#B2C7BC", 3)

    def subject(x, sign, scale, name):
        # 统一侧面人台。用台词的动作标记朝向，背景网格显示眼位和镜内留量。
        rid = int(hashlib.sha256(name.encode()).hexdigest()[:4], 16)
        body = "#12272F"
        hair = "#10232A"
        light = (_SAND, "#C4CAA8", "#E4BDA0", "#D5DABC")[rid % 4]
        color = ("#386765", "#775143", "#426172", "#4A5B5C")[rid % 4]
        lead = name == row["actor"]
        look = row.get("performance", {}).get("look", "") if lead else ""
        color = next(
            (
                c
                for word, c in (
                    ("灰褐", "#756056"),
                    ("深褐", "#754633"),
                    ("土黄", "#927040"),
                    ("灰麻", "#60767A"),
                    ("深青", "#335B60"),
                )
                if word in look
            ),
            color,
        )
        if "靛蓝" in look:
            color = "#415F75"
        elif "褐色" in look:
            color = "#886041"
        if "头巾" in look:
            hair = "#ABAC95"
        direction = (pose["gaze"] if pose else row["eyeline"].split(" → ")[-1]) if lead else ""
        low = re.search("垂|下方|向下|低|俯|手|字迹|木牍|袖口|笔尖|补丁|钱币|布面|布边|布角|案上", direction) and not re.search(
            "抬|直视|远", direction
        )
        high = re.search("仰|向上", direction)
        angle = 0.30 if low else (-0.13 if high else 0.01)
        shift = 48 if lead and re.search("前倾|前探|倾身", pose["text"] if pose else row["action"]) else 0
        dy = (44 if re.search("束发|发髻|头巾", look) else 13) * scale

        def point(u, v, head=True):
            if head:
                if "长脸" in look:
                    v *= 1.09
                    u *= 0.93
                elif "圆脸" in look:
                    u *= 1.10
                elif "方脸" in look and v > 90:
                    v += 9
                u, v = (u * math.cos(angle) - v * math.sin(angle), u * math.sin(angle) + v * math.cos(angle))
                u += shift
            if board:
                # 桌面占下三分之一，保留肩肘、视线和面部，避免手臂挡脸。
                return round(x + u * sign * scale), round(244 + v * scale * (1 if head else 0.84))
            return round(x + u * sign * scale), round(300 + dy + v * scale)

        def polygon(points, fill, head=True):
            d.polygon([point(*p, head) for p in points], fill)

        def line(points, fill, weight, head=True):
            d.line([point(*p, head) for p in points], fill, weight)

        polygon(
            [
                (-340, 790),
                (-281, 348),
                (-239, 304),
                (-68, 239),
                (-62, 78),
                (44, 115),
                (58, 227),
                (208, 292),
                (256, 373),
                (310, 790),
            ],
            body,
            False,
        )
        polygon([(-66, 75), (55, 102), (62, 232), (3, 284), (-76, 238)], "#876E56", False)
        polygon(
            [
                (-96, 195),
                (-18, 260),
                (7, 328),
                (72, 209),
                (205, 289),
                (262, 401),
                (168, 689),
                (16, 482),
                (-124, 442),
                (-220, 289),
            ],
            color,
            False,
        )
        polygon([(-8, 343), (-79, 661), (-15, 660), (110, 267), (69, 211)], body, False)
        line([(-238, 304), (-94, 195), (-21, 260), (9, 331), (69, 211), (213, 296)], light, 5, False)
        line([(70, 215), (-52, 628)], light, 3, False)
        polygon(
            [
                (-107, 52),
                (-107, -62),
                (-67, -111),
                (14, -132),
                (83, -103),
                (114, -68),
                (126, -24),
                (119, -9),
                (144, 26),
                (141, 34),
                (121, 40),
                (125, 55),
                (119, 58),
                (123, 69),
                (115, 81),
                (109, 115),
                (98, 122),
                (63, 122),
                (-19, 95),
            ],
            light,
        )
        polygon([(-52, 34), (7, 70), (98, 122), (62, 130), (-35, 104)], "#A88F69")
        back = -142 - (rid % 4) * 8
        polygon(
            [
                (-134, 10),
                (-135, -79),
                (-92, -144),
                (-13, back),
                (78, -137),
                (124, -94),
                (122, -69),
                (51, -86),
                (12, -71),
                (-3, -4),
                (-25, 20),
                (-38, 78),
                (-94, 103),
            ],
            hair,
        )
        polygon([(-106, -81), (-60, -121), (7, back + 18), (62, -121), (-46, -90)], "#243E46")
        if "头巾" in look:
            polygon([(-104, -108), (-155, -49), (-142, 6), (-175, 128), (-105, 98), (-51, -32)], hair)
            line([(-115, -69), (-48, -119), (36, -134), (98, -106)], "#DCDCC1", 10)
        elif re.search("束发|发髻|盘髻", look):
            art.dot(d, *point(-96, -131), 42 * scale, hair)
            line([(-127, -107), (-82, -135), (-53, -149)], "#AA8555", 7)
            if "木簪" in look:
                line([(-177, -118), (-45, -153)], "#C4A16C", 12)
                art.dot(d, *point(-179, -118), 13 * scale, "#D4B77D")
        if "须" in look and "无须" not in look:
            polygon([(23, 89), (85, 112), (115, 87), (107, 141), (69, 168), (45, 121)], hair)
            line([(92, 50), (105, 47), (121, 50)], hair, 6)
        if re.search("皱纹|眼角细纹|老年|六十|七十", look):
            for v in (6, 15):
                line([(42, v + 4), (62, v - 2), (74, v)], "#936F57", 3)
        polygon([(-57, -9), (-41, -19), (-18, -6), (-14, 30), (-34, 40), (-54, 21)], light)
        line([(-45, 0), (-34, -3), (-25, 15)], "#876E56", 3)
        thought = (pose["expression"] if pose else row["emotion"] + row["action"]) if lead else ""
        brow = -53 if re.search("急|不服|眉.{0,4}(?:蹙|皱|紧)|担心|坚定", thought) else -34
        tip = -57 if re.search("挑|疑问|探究|扬", thought) else -30
        line([(47, brow), (70, brow - 2), (103, tip)], body, 8)
        closed = bool(re.search("微垂|闭眼|眯|合眼", thought))
        opening = 1 if closed else 11 if re.search("抬|忽然|猛|睁|直视|惊", direction) else 6
        line([(65, -3), (83, -5 - opening), (98, -8)], body, 5)
        if not closed:
            art.dot(d, *point(89, -6 if not low else -1), 5 * scale, body)
        mouth = (
            45
            if re.search("笑|微扬|宽慰|释然|微松", thought)
            else 73
            if re.search("下压|收紧|轻咬|叹", thought)
            else 59
        )
        if re.search("微张|轻叹|张口|欲言|微动", thought):
            polygon([(93, mouth), (111, 54), (124, 57), (118, 69), (105, 68)], body)
        else:
            line([(88, mouth), (109, 57), (121, 57)], body, 8 if re.search("抿|紧", thought) else 4)
        return point(151, -6), angle

    if warn:
        _fittext(d, (800, 455), "退回核查", 1160, _SAND, 86, "mm")
    elif row["role"] == "情境" and (scene := prop_blocking.arrange(row)):
        prop_blocking.draw(d, row, None, scene)
    elif row["actor"] and row["role"] == "人物":
        left = row["side"] == 0
        sign = 1 if left else -1
        both = len(row["people"]) > 1
        scale = (
            1.10
            if (not pose and row["contact"]) or both
            else {"特写": 1.8, "近景": 1.54, "大特写": 1.89, "胸像": 1.36, "双人中景": 1.2, "中景": 1.08}.get(
                row.get("lens") or row["size"], 1.18
            )
        )
        x = 380 if both else (455 if pose or row["contact"] else 539)
        if not left:
            x = w - x
        (tx, ty), angle = subject(x, sign, min(scale, 1.13) if board else scale, row["actor"])
        if both:
            subject(w - x, -sign, 1.10, row["people"][1])
        if pose and not both:
            if board:
                prop_blocking.draw(d, row, pose, board, (tx, ty))
                return im
            _pose_overlay(d, x, sign, tx, ty, angle, pose)
            return im
        if row["contact"]:
            # 用操作框标出手物关系，不为缺少参考的道具画虚构外形。
            center = 800 if both else x + 516 * sign
            d.rounded_rectangle((center - 168, 543, center + 168, 709), 21, fill=_INK, outline=_TEAL, width=4)
            arm = (x + sign * 173, 750, x + sign * 289, 700, center - sign * 145, 646)
            d.line(arm, fill="#203135", width=56, joint="curve")
            d.line(arm, fill="#799E93", width=38, joint="curve")
            d.ellipse((arm[-2] - 24, arm[-1] - 24, arm[-2] + 24, arm[-1] + 24), fill=_SAND)
            _fittext(d, (center, 624), row["operation"] or "动作区", 218, _TEAL, 38, "mm")
            dest = (center, 525)
        else:
            dest = (tx + sign * (337 if both else 445), ty + round(670 * angle))
        art.arrow(d, tx, ty, *dest, _TEAL)
        _fittext(d, (x, 780), row["actor"], 525, "#F5EFDB", 42, "mm")
        if both:
            _fittext(d, (w - x, 780), row["people"][1], 450, "#F5EFDB", 42, "mm")
        else:
            _fittext(d, (1090 if left else 510, 780), row["focus"], 582, _TEAL, 36, "mm")
    else:
        label = (row["operation"] or "操作区") if row["contact"] else row["role"]
        _fittext(d, (800, 341), label, 400, _TEAL, 36, "mm")
        _fittext(d, (800, 460), row["focus"], 1150, "#FAF6E8", 74, "mm")
        d.line((655, 556, 945, 556), _SAND, 5)
    _fittext(d, (95, 97), f"{row['index']:02}    /    {row['size']}", 231, "#F5EFDB", 30)
    _fittext(d, (1505, 97), "构图预排", 460, _TEAL, 30, "rm")
    return im


def _plates(s, pack, folder, checked):
    """和图版绘制函数共用原图，并在每次生成此预览时独立校验，避免沿用旧的解码缓存。"""
    m = s.get("match")
    if m:
        gallery = {e["id"]: e for e in pack["gallery"]}
        entries = [gallery[m[k]] for k in ("image", "other", "document") if m.get(k)]
        if m.get("box") or m.get("layout") == "局部对读":
            from .sight import box_ok

            if not box_ok(m.get("box")):
                raise ValueError
    else:
        entries = [dict(pack["official_photo"], file="collection.jpg")]
    if not entries:
        raise ValueError
    for e in entries:
        name = e["file"]
        key = (name, e["sha256"])
        if key in checked:
            continue
        if not re.fullmatch(r"collection\.jpg|plate-\d+\.img", name):
            raise ValueError
        path = folder / name
        if (
            path.resolve().parent != folder
            or path.is_symlink()
            or hashlib.sha256(path.read_bytes()).hexdigest() != key[1]
        ):
            raise ValueError
        checked.add(key)
    return entries


def _beam(d, x, y, angle, width, tint, radius=248):
    """俯视关系图。半径是排版尺寸，箭头、扇形与遮罩只表示相对变化。"""

    def pt(a, r):
        return x + math.cos(math.radians(a)) * r, y + math.sin(math.radians(a)) * r

    for r in range(radius, 74, -3):
        k = (0.25 + 0.75 * (1 - r / radius)) * tint
        shade = tuple(round(a + k * (b - a)) for a, b in zip((16, 37, 36), (255, 192, 87)))
        d.pieslice((x - r, y - r, x + r, y + r), angle - width, angle + width, fill=shade)
    for a in (angle - width, angle + width):
        art.line(d, [pt(a, 76), pt(a, radius)], "#937748", 2)
    d.ellipse((x - 72, y - 72, x + 72, y + 72), fill="#263D3A", outline="#758679", width=2)
    d.arc((x - 78, y - 78, x + 78, y + 78), angle + width, angle + 360 - width, fill=art.GOLD, width=16)
    art.dot(d, x, y, 18, "#FFE39B")
    art.arrow(d, *pt(angle, 31), *pt(angle, radius - 15), art.PALE)


def _desk_lamp(d, x, *, offset=0, paper=None, hand=False):
    """日常类比用同一台灯的不同投光方向，或同一方向的不同遮挡程度。"""
    table = 498
    source = x + 46
    left = source - 111 + offset
    right = source + 111 + offset
    if paper is not None:
        right -= paper
    art.line(d, [(x - 236, table), (x + 240, table)], art.MUTE, 4)
    # 遮挡仅改变纸片下游的光斑，纸片上方的起始光束保持一致。
    edge = source + 66 - (paper or 0) * 0.48
    occlusion = [(source + 66, 355), (edge, 355)] if paper else []
    d.polygon(
        [(source - 27, 234), (source + 27, 234), *occlusion, (right, table), (left, table)], fill="#966B36"
    )
    art.line(d, [(left, table), (right, table)], art.GOLD, 10)
    art.line(d, [(x - 154, 482), (x - 154, 296), (source, 169)], art.PALE, 12)
    art.line(d, [(x - 218, 489), (x - 87, 489)], art.PALE, 15)
    art.dot(d, x - 154, 296, 17, art.PALE)
    d.polygon(
        [
            (source - 24, 156),
            (source + 24, 156),
            (source + 76 + offset * 0.3, 241),
            (source - 76 + offset * 0.3, 241),
        ],
        fill=art.BLUE,
    )
    if paper is not None:
        if hand:
            # 侧面手掌与手腕的简图。只表示遮挡位置。
            d.rounded_rectangle((edge,346,edge+102,365),radius=9,fill="#F0C49C")
            d.rounded_rectangle((edge+48,337,edge+110,369),radius=12,fill="#E6B487")
            art.line(d,[(edge+92,353),(edge+135,354)],"#E6B487",22)
            art.line(d,[(edge+60,353),(edge+30,338)],"#F0C49C",10)
            art.line(d,[(edge+128,354),(edge+160,354)],"#70ACB4",29)
        else:
            art.line(d, [(edge, 355), (edge + 126, 355)], art.PALE, 16)
        art.arrow(d, edge + (96 if paper else 20), 313, edge + (20 if paper else 96), 313, art.GOLD)


def _lamp_picture(row):
    """仅复用已有宫灯示意的轮廓。画框坐标均相对于此图，不是馆藏摄影坐标。"""
    spec = row["diagram"]
    mode = spec["mode"]
    bg, gold, cyan, pale = "#102524", art.GOLD, art.BLUE, art.PALE
    im = Image.new("RGB", (1280, 720), bg)
    d = ImageDraw.Draw(im)
    # 一个无文字的独立示意层。避免旧版通用标题或路径覆盖本镜的口播焦点。
    shape = art.lamp_view(
        {"direction": {"style": ""}, "title": "", "shots": [{}]},
        {"label": "", "index": 1, "kind": "", "evidence": [], "lines": [{"text": ""}]},
        0,
        0,
    )
    spec.update(basis="art.lamp_view 结构简图", canvas=list(shape.size), views=[])
    if mode not in ("light", "dual", "summary"):
        draw = ImageDraw.Draw(shape)
        draw.rectangle((60, 155, 296, 403), fill=bg)
        draw.rectangle((60, 403, 281, 559), fill=bg)
    route = [
        (342, 341),
        (354, 300),
        (365, 278),
        (398, 263),
        (442, 278),
        (485, 329),
        (554, 359),
        (550, 422),
        (569, 478),
    ]
    full, shade = (260, 150, 705, 554), (263, 241, 458, 447)
    voice = " ".join(l["text"] for l in row["lines"])

    def title(x, y, text, color=pale, size=30, anchor="mm"):
        art.tx(d, x, y, text, size, color, "b", anchor)

    def rule():
        for y in range(151, 552, 20):
            art.line(d, [(640, y), (640, y + 9)], "#5A7A70", 2)

    def view(box, window, *, path=False, cavity=False):
        # 单独记下画框、位移和缩放，便于后续在同一示意底稿上重放。
        x0, y0, x1, y1 = window
        crop = ImageOps.contain(shape.crop(box), (x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
        left, top = round((x0 + x1 - crop.width) / 2), round((y0 + y1 - crop.height) / 2)
        im.paste(crop, (left, top))
        spec["views"].append({"crop": list(box), "dest": [left, top, left + crop.width, top + crop.height]})

        def xy(x, y):
            return (
                left + round((x - box[0]) * crop.width / (box[2] - box[0])),
                top + round((y - box[1]) * crop.height / (box[3] - box[1])),
            )

        if cavity:
            # 只作光晕，不沿未经考证的“内壁”画线。
            u, v = xy(561, 448)
            for r in range(50, 0, -1):
                k = (50 - r) / 50
                art.dot(
                    d, u, v, r, tuple(round(a + k * (b - a)) for a, b in zip((51, 89, 81), (157, 227, 218)))
                )
        if path:
            track = [xy(*v) for v in route]
            art.line(d, track, "#123532", 8)
            art.line(d, track, cyan, 3)
            for i, (a, b) in enumerate(itertools.pairwise(track)):
                if i in (1, 4, 7):
                    art.arrow(d, *a, *b, cyan)
                else:
                    art.dot(d, *b, 5, cyan)
            art.dot(d, *track[-1], 9, cyan)
            art.dot(d, *track[-1], 4, bg)
        return xy

    def callout(point, end, word, color):
        x, y = end
        right = x > point[0]
        art.line(d, [point, (x - 24 if right else x + 24, y), end], color, 3)
        art.dot(d, *point, 8, color)
        art.dot(d, *point, 3, bg)
        title(x + 13 if right else x - 13, y, word, color, 28, "lm" if right else "rm")

    title(56, 61, f"{row['index']:02}", gold, 32, "lm")
    title(140, 60, spec["title"], pale, 38, "lm")
    title(1224, 62, "结构示意   /   非实物图   ·   非测绘比例", art.MUTE, 24, "rm")
    art.line(d, [(56, 104), (1224, 104)], "#48726C", 2)
    if mode == "hand_shade":
        rule()
        for column, amount, caption in ((306,120,"手掌遮光"),(908,0,"向右移开手掌")):
            _desk_lamp(d,column,paper=amount,hand=True)
            title(column,559,caption,gold)
    elif mode in ("desk", "paper", "compare_shade"):
        rule()
        if mode == "desk":
            _desk_lamp(d, 306, offset=-111)
            _desk_lamp(d, 910, offset=112)
            title(640, 560, "照向不同位置", gold)
        else:
            _desk_lamp(d, 306, paper=120)
            title(315, 559, "纸片遮挡", gold)
            if mode == "paper":
                _desk_lamp(d, 907, paper=0)
                title(948, 559, "移开纸片", gold)
            else:
                view(shade, (688, 126, 1215, 522))
                title(948, 559, "活动灯罩", cyan)
    elif mode == "question":
        if "台灯" in row["frame"]:
            _desk_lamp(d, 314, offset=-56)
        else:
            view(full, (74, 147, 613, 546))
        if voice.count("？") > 1:
            for i, text in enumerate([t for t in voice.split("？") if t][:2]):
                _fittext(d, (943, 263 + 156 * i), text + "？", 534, gold if i == 0 else cyan, 50, "mm")
        else:
            title(912, 244, "光 ？", gold, 70)
            title(912, 421, "烟 ？", cyan, 70)
    elif mode in ("locate", "locate_both", "pair"):
        where = view(full, (94, 129, 647, 579))
        d.rounded_rectangle((*where(282, 253), *where(432, 424)), 9, outline=gold, width=5)
        title(927, 260 if mode != "locate" else 335, "活动灯罩", gold, 45)
        if mode != "locate":
            art.line(d, [where(*p) for p in route[2:7]], cyan, 7)
            title(927, 417, "宫女右臂", cyan, 45)
        if mode == "pair":
            title(927, 330, "调节亮度与方向", pale)
            title(927, 486, "灰尘可沿右臂进入体内沉积", pale)
    elif mode in ("edge", "return", "variable"):
        zoom_box, wide_box = (65, 136, 610, 527), (663, 136, 1202, 527)
        if mode != "variable":
            wide_box, zoom_box = zoom_box, wide_box
        wide = view(full, wide_box, path=mode == "return")
        zoom = view(shade, zoom_box)
        rule()
        d.rounded_rectangle((*wide(282, 253), *wide(432, 424)), 9, outline=gold, width=4)
        zx, zy = zoom(355, 409)
        if mode == "variable":
            art.arrow(d, zx - 90, zy + 40, zx + 90, zy + 40, gold)
            art.arrow(d, zx + 90, zy + 40, zx - 90, zy + 40, gold)
        else:
            art.line(d, [zoom(304, 406), zoom(414, 406)], "#FFE7B2", 8)
            d.ellipse((zx - 36, zy - 36, zx + 36, zy + 36), outline=pale, width=3)
        title((zoom_box[0] + zoom_box[2]) // 2, 565, "活动灯罩" if mode == "variable" else "罩沿观察区", gold)
        title((wide_box[0] + wide_box[2]) // 2, 565, "灯身作参照" if mode == "variable" else "全图定位", cyan)
    elif mode in ("brightness", "direction"):
        rule()
        for x, side in ((410, -1), (1030, 1)):
            if mode == "brightness":
                _beam(d, x, 345, 180, 14 if side < 0 else 35, 0.50 if side < 0 else 1.0)
                caption = "较暗" if side < 0 else "较亮"
            else:
                _beam(d, x, 340, 180 + side * 26, 17, 1)
                caption = "朝向甲" if side < 0 else "朝向乙"
            title(x - 77, 567, caption, gold, 33)
    elif mode == "light":
        view((82, 219, 487, 466), (56, 145, 624, 566))
        rule()
        title(906, 197, "活动灯罩", pale, 38)
        art.line(d, [(906, 241), (906, 300), (780, 300), (780, 368)], gold, 3)
        art.line(d, [(906, 300), (1050, 300), (1050, 368)], gold, 3)
        title(780, 429, "亮度", gold, 42)
        title(1050, 429, "照明方向", gold, 42)
    elif mode == "shape":
        if re.search("中空|内部", voice):
            rule()
            view(full, (70, 133, 597, 523))
            inside = view(full, (683, 133, 1210, 523), cavity=True)
            callout(inside(561, 448), (1070, 377), "中空", cyan)
            title(330, 566, "鎏金表面" if "鎏金" in voice else "外形", gold)
            title(948, 566, "内部", cyan)
        else:
            outline = view(full, (280, 122, 933, 578))
            callout(outline(351, 402), (286, 404), "持灯", gold)
            callout(outline(612, 529), (950, 484), "跪坐", gold)
            source = next((f["claim"] for f in row["sources"] if "博物院" in f["claim"]), "")
            if source and "博物院" in row["frame"]:
                _fittext(d, (1018, 205), source, 402, art.MUTE, 25, "mm")
    elif mode == "arm":
        upper = view((273, 197, 625, 398), (130, 144, 1150, 587))
        art.line(d, [upper(*p) for p in route[2:7]], cyan, 6)
        callout(upper(465, 305), (971, 224), "右臂", cyan)
        callout(upper(308, 359), (248, 337), "灯罩", gold)
    elif mode in ("path", "dual", "summary"):
        if mode == "path":
            view(full, (45, 123, 716, 592), path=True)
            for i, label in enumerate(
                ["燃烧产生的灰尘" if "灰尘" in voice else "部分烟尘", "可沿右臂", "进入体内并沉积"]
            ):
                y = 209 + i * 131
                if i:
                    art.arrow(d, 811, y - 91, 811, y - 42, cyan)
                art.dot(d, 811, y, 24, cyan)
                title(811, y, str(i + 1), bg, 25)
                title(868, y, label, pale, 33, "lm")
        else:
            dual = view((81, 151, 707, 551), (151, 130, 1129, 538 if mode == "summary" else 595), path=True)
            callout(dual(218, 365), (219, 313), "调光", gold)
            callout(dual(450, 288), (1007, 262), "导烟", cyan)
            if mode == "summary":
                title(640, 573, "导烟 ≠ 消烟", pale, 40)
    elif mode in ("space", "limit"):
        body = view((449, 275, 680, 547), (83, 131, 622, 577), cavity=mode == "space")
        if mode == "limit":
            art.line(d, [body(*pt) for pt in route[5:]], cyan, 4)
            art.arrow(d, *body(*route[-2]), *body(*route[-1]), cyan)
        callout(body(569, 478), (565, 471), "体内", cyan)
        if mode == "limit":
            title(910, 261, "可在体内沉积", cyan, 46)
            title(910, 407, "不证明消除全部烟尘" if "消" in voice else "不能据此推算收集比例", pale, 31)
        else:
            title(910, 261, "内部中空", cyan, 48)
            if "缝隙" in voice:
                title(910, 407, "中空 ≠ 表面有缝隙", pale, 36)
    elif mode == "name":
        title(301, 300, "长 信", gold, 124)
        title(301, 453, "现行字形释读", art.MUTE)
        art.arrow(d, 512, 315, 682, 315, gold)
        title(944, 309, "长信宫灯", pale, 80)
        title(944, 453, "名称", art.MUTE)
        claim = next((f["claim"] for f in row["sources"] if "出土" in f["claim"]), "")
        if claim and "出土" in voice:
            _fittext(d, (640, 555), claim, 987, pale, 29, "mm")
    elif mode == "record":
        view(full, (59, 135, 586, 557))
        records = [f for f in row["sources"] if re.search("出土|博物院|现藏|收藏", f["claim"])]
        for i, fact in enumerate(sorted(records, key=lambda r: "出土" not in r["claim"])[:2]):
            y = 185 + i * 208
            title(618, y, "出土" if "出土" in fact["claim"] else "收藏", gold, 27, "lm")
            art.wrap(d, 618, y + 63, fact["claim"], 32, 562, pale, "b")
    else:
        view(full, (200, 125, 1080, 579))
    art.line(d, [(56, 609), (1224, 609)], "#48726C", 2)
    _fittext(d, (56, 661), "口播  /  " + row["focus"], 358, gold, 28)
    _fittext(d, (1224, 661), spec["limit"], 783, art.MUTE, 25, "rm")
    return im


# 只适用于项目附带的 262 × 230 参考照。坐标是图像像素，不表示实物尺寸。
_JAR_SHA = "9a448f723a9ea9acc40530a46ed1b753723d5b72601c40cd9249079214545bb5"
_JAR_BOXES = {
    "neck": [("口沿至罐肩", (53, 5, 209, 82))],
    "ears": [("画面左侧", (15, 98, 59, 146)), ("画面右侧", (203, 98, 247, 146))],
    "lines": [("交叉线条", (39, 43, 114, 105))],
    "gaze": [("左侧圈纹", (34, 37, 116, 109)), ("右侧圈纹", (139, 37, 221, 109))],
    "palette": [("纹样", (37, 51, 126, 132)), ("红褐色区域", (88, 138, 170, 211))],
}


def _jar_picture(row):
    spec = row["diagram"]
    image = (art.ROOT / "media/jar/photo.jpg").read_bytes()
    if hashlib.sha256(image).hexdigest() != _JAR_SHA:
        _issue(row, "reference", "参考照与裁切坐标对应的原照不同，已禁用局部放大。")
        return _layout_image(row), "待核"
    with Image.open(io.BytesIO(image)) as raw:
        photo = raw.convert("RGB")
    spec.update(basis="项目参考照 · 身份待核", canvas=list(photo.size), views=[])
    im = Image.new("RGB", (1280, 720), "#F4EFE5")
    d = ImageDraw.Draw(im)
    _fittext(d, (58, 69), f"{row['index']:02}    {row['label']}", 682, art.INK, 40)
    art.tx(d, 1220, 69, "照片观察   /   身份待核", 24, art.RUST, "b", "rm")
    art.line(d, [(58, 109), (1220, 109)], "#CBBDA8")
    im.paste(photo.resize((524, 460), Image.Resampling.LANCZOS), (61, 145))
    boxes = _JAR_BOXES[spec["mode"]]
    for n, (label, box) in enumerate(boxes):
        bounds = [v * 2 + (61 if i % 2 == 0 else 145) for i, v in enumerate(box)]
        d.rectangle(bounds, outline=("#FFCD80", "#86DDCE")[n], width=4)
        center = 915 if len(boxes) == 1 else 765 + 301 * n
        inset = ImageOps.contain(
            photo.crop(box), (542 if len(boxes) == 1 else 274, 356), Image.Resampling.LANCZOS
        )
        x, y = center - inset.width // 2, 347 - inset.height // 2
        im.paste(inset, (x, y))
        spec["views"].append({"crop": list(box), "dest": [x, y, x + inset.width, y + inset.height]})
        art.tx(d, center, 565, label, 29, art.INK, "b", "mm")
    if spec["mode"] == "ears":
        art.line(d, [(125, 387), (521, 387)], "#FFCD80", 2)
    art.tx(d, 61, 662, "同一张参考照局部放大    /    原图 262 × 230    ·    不补绘缺失部分", 23, art.RUST)
    return im, "参考照局部 · 身份待核"


def _preview(plan, s, row, pack, folder, checked):
    if not any(i["severity"] == "blocking" for i in row["issues"]):
        try:
            if row["plate"]:
                from .cinema import plate, tally

                tally.validate()
                # 三张静帧展示动线。始终取同一已校准的原图，禁止调用视频写入函数。
                im = Image.new("RGB", (1280, 720), "#101B1B")
                for progress, xy, width in [(0, (0, 5), 632), (0.5, (648, 5), 632), (1, (0, 246), 1242)]:
                    view = Image.fromarray(plate.frame(row["plate"], progress)[:, :, ::-1])
                    view.thumbnail((width, 470))
                    im.paste(view, (xy[0] + (width - view.width) // 2 + (19 if progress == 1 else 0), xy[1]))
                return im, "实物投影 · 左上起幅 / 右上进程 / 下方落幅"
            if row["role"] == "图版":
                entries = _plates(s, pack, folder, checked)
                row["images"] = [
                    {
                        "id": e.get("id", "P1"),
                        "kind": e.get("kind", "实物摄影"),
                        "view": e.get("view", ""),
                        "publisher": e.get("publisher", ""),
                    }
                    for e in entries
                ]
                return art.gallery(plan, s, 0.60, pack, folder), "馆藏图版 · 按原取景"
            if row["role"] == "人物" and len(row["people"]) == 1 and len(row["beats"]) == 3:
                _performance(row, plan.get("cast"))
                if any(i["severity"] == "blocking" for i in row["issues"]):
                    return _layout_image(row), "待核"
                return _portrait(row, plan.get("fps", 24)), "构图示意"
            graph = row.get("diagram", {})
            if graph.get("kind") == "lamp":
                return _lamp_picture(row), "结构示意 · 非实物图"
            if graph.get("kind") == "jar" and graph["mode"] in ("detail","hero","curve","return","missing","context"):
                path = art.ROOT / "media/jar/photo.jpg"
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=_JAR_SHA:
                    _issue(row, "reference", "原始照片与已审核版本不同。停止局部预演。")
                    return _layout_image(row), "待核"
                graph.update(basis="项目参考照 · 身份待核", canvas=[262,230])
                if graph["mode"]=="detail":
                    graph["views"]=[{"crop":[33,34,119,109],"dest":[97,183,570,595]}]
            if graph.get("kind") == "jar" and graph["mode"] in _JAR_BOXES:
                return _jar_picture(row)
            draw = {"jar": art.jar_view, "bridge": art.bridge_view}.get(graph.get("kind"))
            if draw:
                # 取整状态才能看齐所有拱券。保留演示过程的镜头取中间状态。
                phase = 0.66 if graph["mode"] in ("tilt", "cos", "rise") else 1.0
                graph["phase"] = phase
                preview = draw(
                    plan, dict(s, motif=graph["mode"]), phase, phase * row["frames"] / plan.get("fps", 24)
                )
                if graph["kind"] == "jar" and graph["mode"] == "comparison":
                    return preview, "背景对照 · 独立资料卡"
                if graph["kind"] == "jar" and graph["mode"] in (
                    "detail",
                    "hero",
                    "curve",
                    "missing",
                    "context",
                    "return",
                ):
                    return preview, "参考照观察 · 身份待核"
                return preview, "结构示意 · 非实测"
        except (OSError, ValueError, KeyError, IndexError, TypeError, Image.DecompressionBombError):
            if row["role"] in ("图版", "实物动作"):
                _issue(row, "reference", "原图、取景或摘要未通过复核。禁用替代画面。")
            else:
                _issue(row, "diagram", "无法绘出专用图解，保留构图预排。", "warning")
    return _layout_image(row), (
        "待核" if any(i["severity"] == "blocking" for i in row["issues"]) else "构图示意"
    )


def _jpg(image, quality):
    data = io.BytesIO()
    image.convert("RGB").save(data, "JPEG", quality=quality, optimize=True)
    return data.getvalue()


def _sheet(book, images):
    rows = book["shots"]
    if len(rows) <= 12:
        picks = list(range(len(rows)))
    else:
        # 优先保留实物动作，其次选择开头、最后一场与均匀覆盖全片的镜头。
        picks = [i for i, r in enumerate(rows) if r["plate"]]
        last = next((i for i in reversed(range(len(rows))) if rows[i]["role"] != "片尾"), len(rows) - 1)
        picks = list(dict.fromkeys(picks + [0, last] + [i for i, r in enumerate(rows) if r["contact"]]))[:12]

        # 全览应当包含实验结果和直接答题镜，不只按固定间隔抽帧。
        for mode in ("angles","pair","inclination","path","dual","direction","brightness","gaze","curve"):
            meaningful=next((i for i,r in enumerate(rows) if (r.get("diagram") or {}).get("mode")==mode),None)
            if meaningful is not None and meaningful not in picks and len(picks)<10:
                picks.append(meaningful)
        for response in book.get("answers", []):
            active=[v-1 for v in response.get("shots",[]) if type(v) is int and 1<=v<=len(rows)]
            if active and not any(i in picks for i in active) and len(picks)<10:
                picks.append(active[-1])

        for who in dict.fromkeys(r["actor"] for r in rows if r["actor"]):
            if len(picks) >= 12 or any(rows[n]["actor"] == who for n in picks):
                continue
            eligible = [i for i, r in enumerate(rows) if r["actor"] == who]
            picks.append(max(eligible, key=lambda i: min(abs(i - j) for j in picks)))

        def coverage(i):
            # 相同时间间距优先此前未展示的人物和手中物，再选确有手势变化的画面。
            def feature(n):
                r = rows[n]
                poses = r.get("performance", {}).get("poses")
                return (r["actor"], poses[1]["prop"] if poses else "", r["size"],(r.get("diagram") or {}).get("mode"))

            poses = rows[i].get("performance", {}).get("poses")
            if rows[i].get("diagram"):
                return (
                    min(abs(i-j) for j in picks) + 2*(feature(i) not in {feature(j) for j in picks}),
                    feature(i) not in {feature(j) for j in picks}, False,
                )
            return (
                min(abs(i - j) for j in picks),
                feature(i) not in {feature(j) for j in picks},
                bool(poses and poses[1]["gesture"] and not poses[1]["offscreen"]),
            )

        while len(picks) < 12:
            picks.append(max(range(len(rows)), key=coverage))
        picks.sort()
    book["overview"] = [i + 1 for i in picks]
    cols = max(1, min(3, len(picks)))
    im = Image.new("RGB", (80 + cols * 626, 182 + math.ceil(len(picks) / cols) * 431), "#F4F1E9")
    d = ImageDraw.Draw(im)
    _fittext(d, (48, 59), book["title"], im.width - 101, _INK, 40)
    _fittext(
        d,
        (48, 112),
        f"静态分镜预排    /    计划 {book['duration']:g} 秒    /    选取 {len(picks)} 镜，共 {len(rows)} 镜    /    {book['fps']} fps",
        im.width - 101,
        "#355F5B",
        24,
    )
    for n, i in enumerate(picks):
        x, y = 50 + 626 * (n % cols), 158 + 431 * (n // cols)
        frame = images[i].resize((606, 341), Image.Resampling.LANCZOS)
        im.paste(frame, (x, y))
        r = rows[i]
        _fittext(d, (x, y + 367), f"{r['index']:02}   {r['label']}", 596, _INK, 25)
        _fittext(
            d,
            (x, y + 400),
            f"{_tc(r['start'], book['fps'])}    {r['preview_kind']}    {'  '.join(r['evidence'])}",
            596,
            "#355F5B",
            19,
        )
    return im


def _details(r, fps):
    camera = r["camera"] + " · " + r["framing"]
    if r.get("bridge_note"):
        yield "接戏建议",r["bridge_note"]
    if r.get("boundary"):
        yield "史实边界",r["boundary"]
    if r["lines"] and r["lines"][0].get("rate"):
        yield "口播预排",f"约 {r['lines'][0]['rate']:.2f} 字/秒，含句中停顿，录音后重测。"
    if r["scene"] and r["role"] in ("人物", "情境"):
        yield "场景", r["scene"]
    yield "摄影", camera
    yield "画面", r["frame"]
    yield "轴线", r["axis"]
    if "performance" in r:
        perf = r["performance"]
        if perf["look"]:
            yield "造型", perf["look"]
        if perf["voice_note"]:
            yield "声线", perf["voice_note"]
    if r["eyeline"]:
        yield "视线", r["eyeline"]
    yield "转场", r["transition"]
    if "diagram" in r:
        spec = r["diagram"]
        yield "图解", spec["title"] + "　·　" + spec["limit"]
        if spec["anchors"]:
            yield "预估", "　→　".join(a["word"] + " " + a["timecode"] for a in spec["anchors"])
    if r["emotion"]:
        yield "情绪", r["emotion"]
    if r["emphasis"]:
        yield (
            "字词",
            "　·　".join(f"≈ {_tc(m['frame'], fps)}　{m['word']} {m['hint']}" for m in r["emphasis"]),
        )
    for cue in r["sound_cues"]:
        yield "拟声", f"≈ {_tc(cue['frame'], fps)}    {cue['text']}"


def _body(r, fps):
    for line in r["lines"]:
        basis = "预估" if line["estimated"] else "计划"
        voice = (
            line["speaker"] + "（画外）"
            if line["offscreen"] and line["speaker"] not in ("旁白", "画外音")
            else line["speaker"]
        )
        yield (
            "台词",
            f"{_tc(line['start'], fps)} – {_tc(line['end'], fps)} · {basis} · {voice}　{line['tone']}",
            line["text"],
        )
    for beat in r["beats"]:
        yield "动作", _tc(beat["start"], fps), beat["text"]


def _evidence(r):
    for item in r.get("images", []):
        yield "图版", "　".join(str(x) for x in item.values() if x)
    for item in r["sources"]:
        yield "依据", "　".join(str(item[k]) for k in ("id", "source", "support", "claim") if item[k])
    if not r["sources"]:
        yield "依据", "剧情与创作，不作史实" if r["kind"] == "演绎" else "本镜未绑定资料"


def _notice(stats):
    voice=stats.get("voice")
    message=(f"预计旁白 {voice['voice_seconds']:.1f} 秒，覆盖 {voice['coverage']:.1%}，最长留白 {voice['max_gap']:.2f} 秒。"
             if voice else "")
    return (
        f"{stats['shots']} 镜　/　{stats['duration']:g} 秒　/　{stats['fps']} fps　/　"
        f"{stats['photo_count']} 镜使用馆藏图版或投影，{stats['estimated_lines']} 句待试音。"
        +message+f"调度核查发现 {stats['blocking']} 项阻断、{stats['warnings']} 项提醒。"
    )


def _direction_text(book):
    return "　·　".join(map(str, book["direction"].values()))


def _md(book):
    # 导演意见及外部事实都只输出为文本，避免变成脚本、图片或任意文件链接。
    def clean(text):
        return re.sub(r"([\\\[\]()!#*_~|>])", r"\\\1", escape(str(text).replace("\n", " ")))

    fps = book["fps"]
    out = [
        "# " + clean(book["title"]) + "　·　分镜预排",
        "",
        clean(book["intent"]),
        "",
        clean(_direction_text(book)),
        "",
        _notice(book["summary"]),
        "",
        _NOTE,
        "",
    ]
    for fid, indices in book["topic_shots"].items():
        refs = "、".join(f"第 {i} 镜" for i in indices) or "未挂接"
        out.append(f"- 选题依据 {clean(fid)}　{refs}")
    if book["answers"]:
        out.extend(["", "## 终稿分问核验", ""])
        for item in book["answers"]:
            refs = "、".join(f"第 {i} 镜" for i in item["shots"])
            out.extend(
                [
                    f"- {clean(item['ask'])}　{refs}　{clean('、'.join(item['evidence']))}",
                    f"  - {clean(item['reason'])}",
                ]
            )
    for v in book["issues"]:
        out.append(
            f"- 第 {v['index']} 镜　{clean(v['message'])}" if v["index"] else "- " + clean(v["message"])
        )
    for r in book["shots"]:
        out.extend(
            [
                "",
                f"## {r['index']:02}　{clean(r['label'])}　/　{r['timecode']}",
                "",
                clean(f"{r['kind']}　·　{r['size']}　·　{r['preview_kind']}"),
                "",
            ]
        )
        out.extend(f"- {key}　{clean(value)}" for key, value in _details(r, fps))
        if r["focus_frame"] is not None:
            out.append(f"- 落点　{clean(r['focus'])}　≈ {_tc(r['focus_frame'], fps)}")
        for key, info, t in _body(r, fps):
            out.append(f"- {key}　{clean(info)}　{clean(t)}")
        out.extend(f"- {key}　{clean(value)}" for key, value in _evidence(r))
    return "\n".join(out) + "\n"


_NOTE = (
    "本册仅含静态分镜，未生成影片。时间码为时、分、秒、帧，出点不包含在本镜。"
    "对白标记“预估”时以录音后计时为准，音效入点为排练建议。人物与道具位置示意不代表史实。自动检查不能替代逐镜审片。"
)


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f2f0eb;color:#172f32;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
header,main{width:min(1180px,94%);margin:auto}header{padding:36px 0 20px}
h1{font:600 clamp(28px,4vw,44px)/1.35 Georgia,"SimSun",serif;margin:7px 0}
small,summary,dt,.cap{color:#34605c;font-size:13px}code{font:14px monospace}
p{margin:7px 0}h2,h3{margin:0}h2{font-size:21px}h3{font-size:16px}strong{color:#90461f}
nav{position:sticky;top:0;z-index:1;background:#143d3f;color:white;display:flex;overflow:auto;padding:8px max(3%,calc(50% - 590px))}
a{color:inherit}nav a{text-decoration:none;padding:4px 12px;font-family:monospace;font-size:16px;border-radius:4px}
nav a:hover,nav a:focus{background:#2b675f}nav a.warn{color:#ffce8a}
article{scroll-margin-top:72px;background:#fffdfa;margin:22px 0 28px;padding:24px;border:1px solid #dedad2;border-radius:9px}
article:target{outline:2px solid #277663}.grid{display:grid;grid-template-columns:minmax(0,46fr) minmax(0,54fr);gap:24px;margin-top:18px}
img{width:100%;max-width:100%;aspect-ratio:16/9;object-fit:contain;display:block;background:#173336}dl{display:grid;grid-template-columns:45px 1fr;margin:10px 0;gap:6px}
dd{margin:0;font-size:14px}dt{padding-top:1px}.txt{font-size:19px;line-height:1.65;font-family:Georgia,"SimSun",serif}
.beat,.speak{padding:7px 12px;border-left:3px solid #c38355;background:#fbf2e8;margin:7px 0}
.beat{background:transparent;border-color:#86bcb4;padding:4px 12px}.beat code{margin-right:9px;color:#236b63}
.issue{color:#803718;padding:3px 9px;background:#fff2de}.cap{display:flex;justify-content:space-between;gap:10px}
summary{cursor:pointer;font-weight:600}details{border-top:1px solid #dedad2;padding-top:8px;margin-top:12px;font-size:14px}
.rhythm{padding:11px 15px;background:#f2f5f1;border-radius:5px;margin:11px 0;font-size:13px;color:#375354}
.rhythm .track{display:grid;grid-template-columns:36px 1fr;align-items:center;gap:9px}
.lane{position:relative;height:12px;background:repeating-linear-gradient(90deg,#ccd9d4 0 1px,#e0e8e3 1px 10%)}
.lane i{position:absolute;height:100%;background:#25746e;border-right:2px solid #f2f5f1;border-radius:2px}
.lane i:nth-child(even){background:#53998c}.lane i.voice{background:#b3592e}
.lane i.tick{top:-2px;height:16px;width:3px;background:#7b5a95;border:0}.lane i.word{width:2px;top:-3px;height:18px;background:#311e16;border:0}
@media(max-width:800px){.grid{display:block}article{padding:14px}.cap{flex-wrap:wrap}header{padding-top:20px}}
@media print{nav{display:none}body{font-size:12px;background:white}article{break-inside:avoid;page-break-inside:avoid;padding:14px}.grid{gap:12px}.txt{font-size:14px}}
"""


def _tracks(row, fps):
    """纯 CSS 共用帧标尺。宽度仅由整数帧比率得出，模型文字只作已转义的提示。"""
    a, b = row["start"], row["end"]
    if b <= a or not row["beats"]:
        return ""

    def pc(frame):
        return f"{100 * (frame - a) / (b - a):.3f}%"

    def span(lo, hi, label, css):
        return f'<i class="{css}" title="{escape(label)}" style="left:{pc(lo)};width:{pc(a + hi - lo)}"></i>'

    def marker(frame, label, css):
        return f'<i class="{css}" title="{escape(label)}" style="left:{pc(frame)}"></i>'

    def track(label, inner):
        return f'<div class="track">{label}<div class="lane">{inner}</div></div>'

    seconds = (b - a) / fps
    beats = "".join(span(v["start"], v["end"], v["text"], "beatTime") for v in row["beats"])
    speech = "".join(span(v["start"], v["end"], v["text"], "voice") for v in row["lines"])
    for marked in row["emphasis"]:
        if marked["frame"] != row["focus_frame"]:
            speech += marker(marked["frame"], marked["word"] + " " + marked["hint"], "word")
    if row["focus_frame"] is not None:
        speech += marker(row["focus_frame"], row["focus"], "word")
    sound = "".join(marker(v["frame"], v["text"], "tick") for v in row["sound_cues"])
    details = ["镜内预排"]
    if row["lines"]:
        lead = (row["lines"][0]["start"] - a) / fps
        tail = (b - row["lines"][-1]["end"]) / fps
        details += [f"开口前 {lead:.1f} 秒", f"收声后 {tail:.1f} 秒"]
    return (
        '<div class="rhythm"><div class="cap"><span>'
        + "　·　".join(details)
        + f"</span><b>{seconds:.2f} 秒</b></div>"
        + track("动作", beats)
        + (track("人声", speech) if speech else "")
        + (track("音效", sound) if sound else "")
        + "</div>"
    )


def _html(book, images):
    fps = book["fps"]

    def esc(value):
        return escape(str(value))

    title = esc(book["title"])
    out = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""",
        f"<title>{title} · 分镜预排</title><style>{_STYLE}</style><body>",
        f'<header id="top"><small>物证工坊　 /　 分镜预排　　{esc(book["mode"])}</small><h1>{title}</h1>',
        f"<p>{esc(book['intent'])}</p><p>{esc(_direction_text(book))}</p>",
        f"<p>{_notice(book['summary'])}</p><small>{_NOTE}</small>",
    ]
    if book["topic_shots"]:
        out.append("<details><summary>查看选题依据对应的镜头</summary>")
        for fid, indices in book["topic_shots"].items():
            refs = "　".join(f'<a href="#s{i}">第 {i} 镜</a>' for i in indices) or "未挂接"
            out.append(f"<p><b>{esc(fid)}</b>　{refs}</p>")
        out.append("</details>")
    if book["answers"]:
        out.append("<details open><summary>终稿分问核验</summary>")
        for item in book["answers"]:
            refs = "　".join(f'<a href="#s{i}">第 {i} 镜</a>' for i in item["shots"])
            out.append(
                f"<p><b>{esc(item['ask'])}</b>　{refs}　<small>{esc(' · '.join(item['evidence']))}</small></p>"
            )
            out.append(f"<p>{esc(item['reason'])}</p>")
            for q in item.get("supporting_quotes",[]):
                out.append(f'<p><a href="#s{q["shot"]}">补充依据　{esc(q["id"])}　·　第 {q["shot"]} 镜</a>　'
                           f'「{esc(q["quote"])}」<br><small>{esc(q["why"])}</small></p>')
        out.append("</details>")
    for issue in book["issues"]:
        if issue["index"] == 0:
            out.append(f'<p class="issue">{esc(issue["message"])}</p>')
    out.append('</header><nav aria-label="镜号"><a href="#top">↑</a>')
    for r in book["shots"]:
        cls = "warn" if r["issues"] else ""
        out.append(f'<a class="{cls}" href="#s{r["index"]}" title="{esc(r["label"])}">{r["index"]:02}</a>')
    out.append("</nav><main>")
    for r, image in zip(book["shots"], images):
        jpeg = base64.b64encode(_jpg(image, 88)).decode("ascii")
        out.append(
            f'<article id="s{r["index"]}"><div class="cap"><code>{r["timecode"]}</code>'
            f"<span>{r['frames']} 帧　·　{esc(r['size'])}　·　{esc(r['kind'])}</span></div>"
            f"<h2><strong>{r['index']:02}</strong>　{esc(r['label'])}</h2>"
        )
        for issue in r["issues"]:
            out.append(f'<p class="issue">{esc(issue["message"])}</p>')
        out.append(
            f'<div class="grid"><div><img loading="lazy" src="data:image/jpeg;base64,{jpeg}" alt="{esc(r["preview_kind"])}">'
            f"<small>{esc(r['preview_kind'])}</small><dl>"
        )
        for key, value in _details(r, fps):
            out.append(f"<dt>{key}</dt><dd>{esc(value)}</dd>")
        out.append("</dl></div><div>")
        if r["focus_frame"] is not None:
            out.append(f"<h3>落点　{esc(r['focus'])}　<code>≈ {_tc(r['focus_frame'], fps)}</code></h3>")
        out.append(_tracks(r, fps))
        for key, info, t in _body(r, fps):
            if key == "台词":
                out.append(
                    f'<div class="speak"><small>{esc(info)}</small><div class="txt">{esc(t)}</div></div>'
                )
            else:
                out.append(f'<div class="beat"><code>{esc(info)}</code>{esc(t)}</div>')
        out.append(f"<details><summary>核对图版和依据　{esc(' · '.join(r['evidence']))}</summary>")
        for key, value in _evidence(r):
            out.append(f"<p>{key}　{esc(value)}</p>")
        out.append("</details></div></div></article>")
    out.append("</main></body></html>")
    return "\n".join(out)


def _write(path, data):
    tmp = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def build(plan, pack, folder, *, agent=None):
    """构建纯本地静态分镜。参数 agent 预留兼容，绝不通过它发起推理。"""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    fps = plan.get("fps", 24)
    if type(fps) is not int or fps < 1:
        raise ValueError("帧率须为正整数")
    blocked = {f["id"] for f in pack.get("held", []) if f.get("id")}
    facts = {f["id"]: f for f in pack.get("approved", []) if f["id"] not in blocked}
    cross = pack.get("knowledge", {}).get("admission", {}).get("cross", {})
    if cross:
        from .corroborate import grade

        facts = {i: dict(f, support=grade(cross.get(i, []))) for i, f in facts.items()}
    sides = {}
    rows = []
    rehearsal=None
    from .booklock import snapshot
    reviewed = snapshot(plan, folder)
    if plan.get("mode")=="馆藏档案纪实" or (plan.get("mode")=="新写四幕" and plan.get("direction",{}).get("required")):
        from .narration_track import propose
        plan,rehearsal=propose(plan)
    for i, s in enumerate(plan["shots"], 1):
        rows.append(_row(s, i, facts, sides, rows[-1] if rows else None, fps))
    book = {
        "version": 1,
        "reviewed": reviewed,
        "title": plan.get("title", "分镜预排"),
        "intent": plan.get("direction", {}).get("intent", ""),
        "mode": plan.get("mode", ""),
        "duration": plan["duration"],
        "fps": fps,
        "shots": rows,
        "issues": [],
    }
    _story_map(book, plan.get("direction", {}), facts)
    if pack.get("gallery"):
        from .view_promises import check as check_views, opening
        photos=[g["id"] for g in pack["gallery"] if g.get("kind")=="实物摄影"]
        for issue in check_views(["".join(l["text"] for l in r["lines"]) for r in rows],pack["gallery"]):
            _issue(rows[issue["index"]-1],"single_view",issue["reason"],"warning")
        first=plan["shots"][0] if rows else {}
        current=first.get("match") or {}
        if opening(current,first,plan,photos)!=current:
            _issue(rows[0],"early_caption","开场提问时已显示后续回答，先展示全貌，再揭示依据。","warning")
    from .reading_notes import attach
    attach(rows,plan)
    if plan.get("mode")=="原创微电影":
        from .cinema.grips import find as grip_changes
        for note in grip_changes(plan["shots"]):
            row=rows[note["index"]-1]
            row["bridge_note"]=note["cue"]
    book["answers"] = _answers(book, folder)
    _audit(book, plan, pack)
    if rehearsal:
        book["rehearsal"]=rehearsal
        for item in rehearsal["issues"]:
            # 已有单镜或邻镜停顿报警不重复登记；其他诊断明确呈现。
            if item["code"]=="pause" and any(
                r["index"]==item["index"] and any(v["code"] in ("cut_pause","pause") for v in r["issues"])
                for r in rows
            ):
                continue
            _issue(book,item["code"],item["message"],"blocking" if rehearsal["status"]=="invalid" else "warning")
    images = []
    checked = set()
    for row, shot in zip(rows, plan["shots"]):
        if any(
            issue["code"] in ("lock", "reference") for issue in book["issues"] if issue["index"] == 0
        ) and (row["plate"] or row["contact"] or row["role"] == "人物" and shot.get("lock")):
            _issue(row, "lock", "待校准实物动作与原图。")
        _sound_cues(row)
        image, kind = _preview(plan, shot, row, pack, folder, checked)
        row["preview_kind"] = kind
        images.append(ImageOps.contain(image, (880, 495), Image.Resampling.LANCZOS))
        book["issues"].extend(row["issues"])
    n = sum(i["severity"] == "blocking" for i in book["issues"])
    book["summary"] = {
        "shots": len(rows),
        "duration": plan["duration"],
        "fps": fps,
        "board_count": len(images),
        "photo_count": sum(r["role"] in ("实物动作", "图版") and r["preview_kind"] != "待核" for r in rows),
        "blocking": n,
        "warnings": len(book["issues"]) - n,
        "estimated_lines": sum(l["estimated"] for r in rows for l in r["lines"]),
    }
    _write(folder / "storyboard.jpg", _jpg(_sheet(book, images), 90))
    if rehearsal and rehearsal["applied"]:
        book["summary"]["voice"]={k:rehearsal[k] for k in ("voice_seconds","max_gap","rate","coverage")}
    _write(folder / "storyboard.html", _html(book, images).encode("utf-8"))
    _write(folder / "shotbook.md", _md(book).encode("utf-8-sig"))
    save(folder / "shotbook.json", book)
    return book
