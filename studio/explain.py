"""把观察、跨器物对照和理想化实验分开。分镜和终审共用同一套约定。"""

import re

GEOMETRY = (
    "只在问到原理或观察角度时引入几何。做实验先引入平面圆片，绕水平轴从正对画面开始倾斜，"
    "假定正交投影。可用零、六十和九十度讲横向不变、纵向收缩的具体结果。"
    "公式若确有必要，先单独讲一般关系。再把每个角度与对应结果放进同一句，单个例子不超过三十字。"
    "接近侧立时，变窄的是投影。写成圆片本身缩短或只剩一条线会误导观众。"
    "收回到照片时说清罐身有曲面，不能由圈纹宽高反推出实物倾角、原貌或背面数量。"
    "名词先出场再用『这枚』或『那张』。不安排观众移动视线代替固定轴转动。"
    "原照片只有一面，绝不能认定纹样原来是正圆、正看就是圆，或扁的原因已经查明。只能问为何显扁。"
    "从原照上一处纹样直接切到平面圆实验，不引入碗、杯子、杯垫或硬币等其他道具。"
    "观察和原理足以回答时不要另加年代及分布，别为凑长而连续描述同一细节。"
    "只在问题需要时引入文化背景或馆藏对比。对照一镜一个对象，单独列来源和文字，勿配原照。"
)


def has_projection(claims):
    return any("正交投影" in c and "平面圆" in c for c in claims.values())


def model_issues(lines, claims):
    # 连读审查，句子可能跨镜。确定性检查主语、参数和模型适用边界，仍交独立史审。
    if not has_projection(claims):
        return []
    text = "".join(lines)
    problems = []
    if any(not re.search(r"(?:并非|并不是|不是|不会|不等于|不能说|不能把|难道)$",text[:m.start()])
           and not re.match(r"(?:吗|么|[？?])",text[m.end():])
           for m in re.finditer(r"(?:圆纸片|圆片|纸片)(?:本身)?(?:变成|缩成|成了|只剩下?)一条(?:直线|线段|线)",text)):
        problems.append("区分圆片和投影。到九十度时请明确说变成线段的是圆片的正交投影，圆片本身不变。")
    if re.search(
        r"(?:不是|没有|并非|因为).{0,4}画(?:歪|扁|错|成椭圆)(?:了|的|[，。；])", text
    ):
        problems.append("不能断言制作者是否画歪。只讲眼前的轮廓及原貌无法判定的原因。")
    for phrase in re.findall(r"[^。？！]+[。？！]?", text):
        if re.search(
            r"(?:圈纹|圆纹|纹样|罐上|照片).{0,22}(?:原本|本来|原来|起初|原先|原样|正看|正对着看|正面看|正对时|画的)[就也还真为是个只的曾]*正?圆",
            phrase,
        ) and not re.search(
            r"难以|不能|不知|不一定|无法|假[定设如]|果真|真是|是不是|是否|未必|未能|吗|真的是|平面圆|模型|？",
            phrase,
        ):
            problems.append(
                "照片不能证明纹样正看是圆的。用可见的浅色圈纹引出问题，不要预设原貌。"
            )
            break
    for noun in ("硬币", "圆片", "圆纸片", "纸片"):
        first = text.find(noun)
        if first >= 0 and re.search(r"[这那][枚个张块]$", text[:first]):
            problems.append(f"先引入{noun}，再用指代词。也可以直接描述平面圆。")
    if not re.search(r"正交投影|[余馀]弦|平面圆|[六九]十度|水平轴|投影.{0,5}缩", text):
        return problems
    if not all(
        re.search(pattern, text)
        for pattern in ("正交投影", "水平轴|横轴|水平直径", "平面|圆片|纸片|硬币")
    ):
        problems.append("先说清平面圆绕水平轴倾斜、采用正交投影，再解释宽高变化。")
    if re.search("只把视线|移动视线|视线慢慢转|转动视线|硬币不动", text):
        problems.append("固定视线，只转动平面圆，避免把侧移视线当作绕水平轴转动。")
    if re.search("照片|罐|圈纹|纹样", text):
        surfaces = re.finditer(
            r"曲面|弯曲|弧度|曲率|不是平面|并非平面|弯的|弧面|罐肩.{0,5}弯", text
        )
        # 开头可能先观察弧面，实验之后才再次回到罐身说明限制。
        boundary = any(
            re.search(
                r"不能|不可|未必|没法|无法|量不出|算不出|推不出|不等于|不适用|只适用|不代表|别拿|只能.{0,5}(解释|演示)|不宜|不符合|别把|不直接|仅适用|不该|并不适合|不足以|不意味着",
                text[max(0, marker.start() - 40) : marker.end() + 70],
            )
            for marker in surfaces
        )
        if not boundary:
            problems.append(
                "从演示回到实物时须说明罐身是曲面，不能直接套公式反推倾角。"
            )
        for i, line in enumerate(lines, 1):
            for phrase in re.split("[。！？；]", line):
                if re.search(
                    r"(倾角|角度).{0,5}(就是|等于|是|为|有).{0,3}度|反推|倒推|推算|测得|算出.{0,5}角",
                    phrase,
                ) and not re.search(
                    "别|无法|不能|不宜|不可以|不可|没法|并非|不代表|难以|未必|不足以|假[定设]|平面|模型|演示|圆片|实验",
                    phrase,
                ):
                    problems.append(
                        f"第{i}镜勿由圈纹宽高倒推实物倾角。改成只给模型倾角、观察投影结果。"
                    )
    return problems


def jar_mode(ids, text):
    """根据台词的主语筛选依据。优先跨馆对照，防止一镜多种依据时拿照片冒充他器。"""
    scope = set(ids)
    subject = re.sub("双耳彩陶罐|双耳罐", "罐", text)
    if scope & {"J3", "J4", "J5"} and (
        not scope & {"J1", "J2", "J6"}
        or re.search("马家窑|马厂|半山|博物馆|临夏|四组|四大圈|黄河", text)
    ):
        return "comparison", "文化|马厂|半山|博物馆|临夏|四组|四大圈|黄河"
    if scope & {"J6", "J2"} and re.search(
        "曲面|弧度|弯曲|弧面|曲率|罐肩.{0,5}弯|套用|反推|倒推|回到.{0,7}罐.{0,12}几何|不是罐上|不等于罐|区别于|不能.{0,12}原貌",
        text,
    ):
        return "curve", "曲面|弧度|弯曲|弧面|曲率|罐肩|套用|反推|倒推"
    if "J6" in scope and (
        not scope & {"J1", "J2"}
        or re.search(
            r"正交|平面|投影|六十度|九十度|水平轴|余弦|圆片|纸片|硬币|六十|直径|半径|宽度|高度|压扁",
            text,
        )
    ):
        for mode, pattern in (
            ("angles", "九十度|90°|一条线|一根线|压成线"),
            ("pair", "零度.{1,24}六十度|正圆.{0,12}六十度|正对.{0,24}(?:六十度|一半)"),
            ("sixty", "六十度|60°|一半"),
            ("inclination", "夹角|垂直于|垂直落|垂直投|从侧面|量的是|角度指"),
            ("cos", "余弦|绝对值|公式"),
            ("rewind", "归零|转回|回到正面"),
            (
                "tilt",
                "转动|倾斜|在转|倾角|偏|侧过|斜着|缩|瘦|变窄|变扁|压扁|越来越|抬起",
            ),
            ("front", "正交投影|平面圆|正对"),
        ):
            if re.search(pattern, text):
                return mode, pattern
        return "plane", "平面|圆片|纸片|硬币"
    if "J1" in scope:
        if re.search("小耳|环耳|双耳|耳朵|一只耳|两耳|耳部", subject):
            return "ears", "小耳|环耳|耳朵|一只耳|两耳|耳部"
        if re.search("罐口|颈|口沿|罐肩|肩部", subject):
            return "neck", "罐口|口沿|颈部|罐肩|肩部"
    for mode, pattern in (
        ("missing", "背面|全部|展签|另一面|另一侧"),
        ("palette", "红褐|颜色|色块"),
        ("gaze", "左边.*右边|两处|两个圈|对称|左右|一左一右"),
        ("detail", "一处浅色|第一处|这处|其中一处|一处圈纹|一个圈纹"),
        ("lines", "交叉|线条|交织"),
    ):
        if re.search(pattern, text):
            return mode, pattern
    return "hero", "圈纹|照片"


_MATH = {
    "inclination": "以投影面为基准量出夹角。两条垂直于投影面的投影线标出投影高度。",
    "plane": "保持正对，呈现横纵相同的直径。",
    "front": "从正对的圆开始，标出横向与纵向。",
    "tilt": "沿水平轴从正对逐渐倾斜，横向参照保持不变，纵向投影缩短。",
    "rewind": "让倾角逐渐归零，纵向投影回到原直径。",
    "sixty": "保持六十度，让宽、高两条刻度同时入画。",
    "cos": "对照宽高条和余弦关系，倾角增大，纵向缩短。",
}
_STATE = {
    "inclination": "正交投影的侧视图，圆片倾斜，投影面不动",
    "plane": "正对的平面圆，横纵等长",
    "front": "零度正投影与垂直投影线的定义",
    "tilt": "倾斜过程中的投影轮廓与水平参照",
    "sixty": "六十度静态示例及宽高条",
    "cos": "倾角变化中的投影轮廓与余弦式",
    "rewind": "从椭圆回到正圆的投影过程",
}
_PHOTO = {
    "detail": "在原照片内单独放大一处圈纹，保留交叉线条，不补绘器身。",
    "hero": "从原照全貌引向肩腹的圈纹，暂不判断原始形状。",
    "neck": "从口沿、窄颈看到向两侧展开的肩部。",
    "ears": "保留全貌，在同一画面中指出两侧小耳。",
    "lines": "定位浅色圈纹，指向圈内的交叉线条。",
    "gaze": "分别对照左、右两处可见的圈纹。",
    "palette": "对照圈纹与下方红褐色区域，不作颜料鉴定。",
    "curve": "回到罐身曲面，标明平面示意不能反推实物。",
    "missing": "保留原始视角，未拍到的部分留白，不补出背面。",
}


def assign(shots, pack):
    if pack.get("case") != "jar":
        return
    facts = {f["id"]: f for f in pack["approved"]}
    for s in shots:
        if s.get("visual") != "jar" or not s.get("lines"):
            continue
        ids = s["evidence"]
        spoken = "".join(k["text"] for k in s["lines"])
        mode, _ = jar_mode(ids, spoken)
        s["motif"] = mode
        s["illustration"] = "source-v1"
        s.pop("comparison", None)
        # 统稿时可能换掉原讲法。图解按新主语重新切起幅、变化与落点。
        s.pop("beats", None)
        # 编剧改口播后旧镜名可能仍承诺上一版才有的实验条件。先对齐再接受独立事实审查。
        if mode in _MATH:
            s["label"] = {
                "front": "正对投影面",
                "inclination": "从侧面量倾角",
                "plane": "正对时的圆",
                "tilt": "圆片倾斜时",
                "rewind": "回到正对",
                "sixty": "六十度时的投影",
                "cos": "从倾角到宽高比",
            }[mode]
        elif mode in ("pair", "angles"):
            s["label"] = "从正对到六十度" if mode == "pair" else "圆、椭圆与线段"
        elif mode in _PHOTO and re.search(
            "碗|硬币|六十度|九十度|归零|公式|纸片|杯口|杯垫", s.get("label", "")
        ):
            s["label"] = "回到实物曲面" if mode == "curve" else "照片中的轮廓"
        if mode in _MATH:
            s.update(
                frame=_STATE[mode] + "。旁列模拟参数。",
                action=_MATH[mode],
                camera="平面图解，水平轴固定。",
            )
        elif mode in _PHOTO:
            s.update(
                frame=_PHOTO[mode],
                action="在原始视角内沿口播指向定位，不延展照片或变更视角。",
                camera="原照局部特写，固定。"
                if mode == "detail"
                else "原照全貌与局部对照，机位固定。",
            )
        if mode == "pair":
            s.update(
                frame="正交投影示意，平面圆从正对到绕水平轴倾斜六十度。",
                action="左右并排对比同宽的圆与椭圆，后者纵向缩至一半。",
                camera="并列正视，固定。",
            )
        if mode == "comparison":
            cards = []
            for n in ids:
                if n in ("J3", "J4", "J5"):
                    f = facts[n]
                    source = pack["sources"][f["source"]]["publisher"]
                    cards.append({"id": n, "source": source, "text": f["claim"]})
            s.update(
                comparison=cards,
                frame="单独展示经核实的对照文字，标明来源。画面不展示参考照。",
                action="先呈现出处，再标出对照对象与资料适用范围。",
                camera="全屏文字卡，固定。",
            )
        if mode == "angles":
            s.update(
                frame="正交投影示意，平面圆绕水平轴，依次标出零度、六十度和九十度。",
                action="横向直径不变，纵向依次为原直径的一倍、一半和零。标明仅为模拟。",
                camera="三栏对比，正视固定。",
            )
