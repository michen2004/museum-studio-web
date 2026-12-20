"""已策展的片段库。时间以帧为单位，旁白、图层及证据随片段移动。"""

from .settings import load, ROOT

BRIDGE = """四处留白|B2|hero|好奇|请盯住桥面下的四块空白。要是把它们全填上，会怎么样？
安济桥|B1|history|平静|这座桥叫赵州桥，也叫安济桥。隋代的匠师李春，设计建造了它。
一跨过河|B2|span|平静|先沿着水面，看这条长长的弧线。主拱从一岸，直接跨到另一岸。
肩在哪里|B2|shoulder|好奇|沿着大拱往两边看。拱背和桥面之间，靠近两端的部分，就是桥肩。
两边各一对|B2|count|轻快|左边两个，右边两个。桥肩上开了四个小拱，这样的桥肩叫敞肩。
一次对照|B2 B4|fill|好奇|现在做个对照。让桥的轮廓保持不动，只把四个小拱填实。
填入的重量|B4|mass|平静|想象填进去的都是石料。每多填一块，桥本身的重量就多一点。
撤去填料|B4|remove|坚定|再把刚才填进去的部分撤掉。你看到的空白，就是省下来的重量。
自重|B4|load|平静|哪怕桥上一个人也没有，桥仍然得担着自己的重量。这就叫自重。
第二个变量|B4|low|好奇|换个问题。桥不动，让水面慢慢上升。水还低时，先从大拱下通过。
水位抬升|B4|rise|紧张|再高一些。注意两边，水面已经碰到了小拱的下沿。
打开的水路|B4|flow|轻快|水位够高，小拱也让水通过。原来空出来的地方，这时多了几条水路。
同一条水线|B4|compare|坚定|把两幅图的水面放在同样的高度。比一比，哪一边留给水的空间更大？
一桥两看|B2 B4|rhythm|感慨|看看这幅构图。大拱的长弧，和小拱的短弧，刚好在两边相互呼应。
换个方向|B3|ribs|好奇|从侧面，只看见一条大弧。换成俯视示意，沿桥的宽度，一道一道数。
二十八道|B3|parallel|平静|二十八道拱券，纵向并列砌筑。这是主拱的组成，和桥肩上的孔要分开数。
读图边界|B4|limits|平静|图上能看出，哪里少了石料，哪里能过水。具体能过多少水，单凭这张图算不出。
被保护的桥|B5|protect|感慨|一九六一年，赵州桥被列入第一批全国重点文物保护单位。
回到四个孔|B2 B4|return|坚定|现在再看这四个小拱。平时，桥轻一些。水高时，又多了过水的通道。"""
JAR = """肩上的圆|J2|hero|好奇|看罐肩上的两个圈。它们像被压扁了。画上去的时候，也是这个样子吗？
先看轮廓|J1|neck|平静|先把目光移到罐口。细窄的颈向两侧展开，肩部在这里转了一个弯。
两个把手|J1|ears|轻快|再往下，左右各露出一只小耳。用这两个位置，可以在照片上画一条参考线。
图案里的线|J2|lines|平静|回到肩部。浅色的圈里，有几组交叉的线。试着跟着其中一条走。
亮处与暗处|J2|palette|感慨|上面的线条密，下面是一大片红褐色。你第一眼先看到了哪里？
视线的变化|J2|gaze|好奇|当视线从左边的圈移向右边，你会发现，它们在照片里向不同方向倾斜。
离开实物|J6|plane|平静|先把陶罐放在一旁。我们另画一个标准的圆，放到一块想象的平板上。
正对镜头|J6|front|平静|让所有视线彼此平行，正对平板。这叫正交投影。圆的宽和高，现在一样。
绕轴旋转|J6|tilt|轻快|抓住水平的那条直径，慢慢转动平板。左右两端不动，上下两端却在靠近。
六十度|J6|sixty|好奇|转到六十度。宽度还是原来那么长，投影的高度只剩下了一半。
一个变量|J6|cos|平静|在这个模型里，高度的缩放比例，等于倾角的余弦值，取绝对值。
回放|J6|rewind|轻快|再把平板转回来。看，轮廓又圆了。我们只改了角度，没改画在板上的线。
回到曲面|J2 J6|curve|坚定|但罐肩是弯的。刚才的演示能说明角度的影响，却没法还原罐上的原始画法。
还缺一面|J2|missing|平静|正面看得到两处，不代表全器只有两处。要接着数，还得看侧面和背面。
对照线索|J3|context|平静|按你提供的线索，马家窑文化距今约五千至四千年。这个年代说的是文化。
下一次观察|J1 J2|return|感慨|下次站在展柜前，试着走到另一侧。哪些线跟着视角变了？再看看展签。"""


def beat(
    label, kind, ids, line, visual, motif, frame, action, camera, sound, tone="平静", speaker="旁白", **kw
):
    return dict(
        label=label,
        kind=kind,
        evidence=ids.split(),
        lines=[dict(text=line, speaker=speaker, tone=tone)] if line else [],
        frame=frame,
        action=action,
        camera=camera,
        sound=sound,
        visual=visual,
        motif=motif,
        **kw,
    )


def series(case, d):
    bridge = case == "bridge"
    text = BRIDGE if bridge else JAR
    result = []
    for row in text.splitlines():
        lab, ids, m, t, line = row.split("|")
        if d["depth"] == "入门":
            if m == "cos":
                line = "角度越接近直角，圆看起来就越扁。你能猜到，最后会变成什么吗？"
            if m == "ribs":
                line = "从上往下看。就像把好些弯弯的纸条，并排放在一起。"
        if d["depth"] == "专业":
            if m == "mass":
                line = "设填料的密度不变。新增质量，等于密度乘以填入的体积。"
            if m == "tilt":
                line = "以水平直径为横轴。横坐标保持不变，纵坐标乘以倾角的余弦。"
        if d["secondary"] == "艺术表现" and m == "fill":
            line = "把这座桥当作一幅画。只填实四处留白，让外轮廓保持原样。"
        if d.get("lens") == "参数实验" and m == "fill":
            line = "只改一个参数。我们把四个小拱的开关关掉，看看填实以后会怎样。"
        if d.get("lens") == "参数实验" and m == "rewind":
            line = "做一次逆向回放。角度慢慢归零，原来那个圆又出现了。"
        kind = (
            "原理"
            if "B4" in ids or "J6" in ids
            else "对照"
            if ids == "J3"
            else "观察"
            if not bridge
            else "史实"
        )
        if m in ("ribs", "parallel"):
            view, act = "俯视分解图", "沿横桥向按次序点亮纵向拱券"
        elif m in ("fill", "mass", "remove", "load"):
            view, act = "固定侧立面对照", "用赭色填块和重力箭头呈现有无填料的差异"
        elif m in ("low", "rise", "flow", "compare"):
            view, act = "锁定水线高度的侧视图", "水面随时间移动，过水区域随孔洞裁切"
        elif m in ("plane", "front", "tilt", "sixty", "cos", "rewind"):
            view, act = "正交投影实验", "联动倾角尺、横轴、纵向半径和投影轮廓"
        elif bridge:
            view, act = "正侧立面示意", "分层描出石拱，沿桥肩依次点亮构件"
        else:
            view, act = "正视原图与局部观察窗", "保留照片边界，按旁白叠加定位线与图像参照"
        sound = "细水声" if m in ("low", "rise", "flow", "compare") else "木质拨音" if bridge else "陶音短响"
        result.append(
            beat(
                lab,
                kind,
                ids,
                line,
                case,
                m,
                lab + " · " + view,
                act + "，重点呈现「" + lab + "」。",
                view,
                sound,
                t,
            )
        )
    return result


def film(d):
    # 旧片的表演和配乐是可选本地资料。缺失时按普通新题完整编写。
    assets = ROOT / "media/ford"
    source = ROOT / "data/ford-cut.json"
    if not source.is_file() or not all((assets / name).is_file() for name in ("room.mp4", "score.flac")):
        return None
    body = load(source)
    if not body or not all((assets / f"s{s['asset']:02}.mp4").is_file() for s in body):
        return None
    opener = beat(
        "七十七年",
        "演绎",
        "F4 F7",
        "一件物证，要等多久，才能摆进展柜？",
        "h3",
        "room",
        "无人展厅，玻璃柜被一束光照亮",
        "远景越过空展柜，光斑掠过玻璃边缘，浮出片名",
        "低机位缓推",
        "远处脚步与低音弦乐",
        "低声",
        seconds=7,
    )
    for s in body:
        s["seconds"] = s["source_end"] - s["source_start"]
        if s["asset"] == 18:
            s["evidence"] = ["F6", "F7"]

    end = beat(
        "物证的去向",
        "史实",
        "F4 F5 F6 F7",
        "它留下，是因为它曾是物证。怎样展出，人们有过争论。",
        "archive",
        "verdict",
        "档案时间线与馆藏物证",
        "审判物证、长期借展、公开展出逐项浮现",
        "固定镜头",
        "纸张摩擦与弦乐收束",
        "感慨",
        seconds=7,
    )
    credit = beat(
        "史料与创作",
        "史实",
        "F8",
        "",
        "archive",
        "credit",
        "馆藏编号与片尾来源",
        "两行来源与虚构说明淡入",
        "固定镜头",
        "弦乐尾奏",
        seconds=3,
    )
    return [opener] + body + [end, credit]
