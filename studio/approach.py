"""选择讲解方法。题目及实际可用媒介优先，画像只改变进入问题的方式。"""

import re

ANGLES = {
    "艺术表现": (
        "造型观察",
        "从一处能认出来的轮廓进入全貌，再回到这个细节检验第一印象。",
    ),
    "历史沿革": (
        "时间与原始记载",
        "以实物或记录确定时间的起点，逐段说明谁做了什么，标明空缺。",
    ),
    "工艺技术": ("结构与作用", "将部位、连接与作用分开验证，没被证实的结构不能推断。"),
    "民俗文化": (
        "人和日常生活",
        "从一件小事辨明人物、场合和先后顺序，保留当时的称谓与语境。",
    ),
    "当代价值": (
        "收藏与解读",
        "从本件可核对的流转记录解释为何保存，区分收藏原因和今天的解读。",
    ),
}


def route(style, angle, question="", child=False):
    if child or style == "绘本故事":
        return "观察与发现", "每次只辨认一个细节，先给一个可指认的小任务，下一句揭晓。"
    if style == "电影叙事":
        if re.search("寄|若|条件|选择|决定|还是|如果|能否", question):
            return (
                "人物抉择与物证",
                "让人物在选择前停下来，用手上物件和前后动作说明不同条件，不替史料决定结局。",
            )
        return (
            "人物抉择与物证",
            "一人要做成一件事，另一人有不同顾虑。让物证改变观众对这场戏的理解。",
        )
    if style == "结构图解":
        return (
            "结构与作用",
            "先指出可见部位和方向，再依次解释它们如何配合。对照图单独标示，图中假设不可冒充实测。",
        )
    if style == "艺术赏析":
        return ANGLES["艺术表现"]
    return ANGLES.get(angle, ("原物与记录", "通过馆藏实物核对原始资料。"))


def orient(d):
    name, method = route(
        d["style"], d["angle"], d.get("intent", ""), d.get("child", False)
    )
    # 不根据职业自动分配实验。将观众的次兴趣变成观察策略，不准虚构跨领域史实。
    pref = d.get("prefs", {})
    secondary = d.get("secondary")
    extra = ""
    if secondary != d["angle"] and pref.get(secondary, 0) >= 0.6:
        if secondary == "艺术表现":
            extra = "用明暗、负形和画面重心引导观察，光影不代表真实开孔。"
        elif secondary == "工艺技术":
            extra = "将判断拆成可以逐项核对的前提和结果，不添加史料没有的参数。"
        elif secondary == "历史沿革":
            extra = "用有据年代或先后次序确定观察位置。"
        elif secondary == "民俗文化":
            extra = "从人的一次日常动作解释语境，演绎要标明。"
        elif secondary == "当代价值":
            extra = "只在史料充分时交代流转与保存。"
    d.update(lens=name, analogy=method + extra)
    return extra
