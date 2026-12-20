"""有对白定本时按镜号、演员名字发放表演任务。摄影导演无权再分配说话人或修改台词。"""

from __future__ import annotations

from .coverage import instructions

SCENE = (
    "你是写实电影表演和摄影导演。对白已经锁定，你只安排演员如何听、如何反应，光线、表演、手势、声音如何变化。"
    "逐项按指定镜号_说话人返回表演卡，不得输出说话人、台词或证据字段，绝不改换角色。"
    "每镜只见该角色，口型可见。对方在画外，不能让画外人物的手或身体抢走操作。不能让人物说出舞台说明。"
    "先说本镜人物看向哪里、表情有何细微变化，接着交代一个有因果的身体动作和手上物件，最后给出可接戏的停点及反应。"
    "关键操作从准备到到位必须同时看清手、物件和操作终点，禁止替换成人脸。身体和物件不能忽然换侧。"
    "切换时空由声音或动作呼应，同一空间承接上次动作，不能每次回到起始姿势。"
    "反打回来先核对同一角色上次的左右手位置。若上次手掌平放在道具上，本次要先让指节收拢，才有攥住又松开的动作。"
    "未确定的方案只表演试探或收手。若人物改了主意，应让观众从具体刺激看出原因。"
    "说话人的名字、地点与光线按给定情景，时长约七秒。tone要引用本句实际说出的词，说明换气、重音及尾音。"
    "当键名含旁白，仅安排无人场景或物件的连续观察，eyes、move、end分别写起幅、变化和落幅，不拍说话的人。"
    "禁止演绎的交易结果、未载事件、器物内部特征或新增历史身份。"
    "只给JSON对象，所有键与表演任务逐个相同，不要shots数组。各键的值结构严格如下"
    '{"label":"短镜名","place":"具体地点","emotion":"情绪前后变化","tone":"重音和停顿",'
    '"frame":"角色名及所在画面位置、光线与道具","eyes":"起始眼神与神态","move":"身体和手部的连贯动作",'
    '"end":"最后的姿态与情绪","sound":"现场环境或拟音"}。'
)

FIELDS = ("label", "place", "emotion", "tone", "frame", "eyes", "move", "end", "sound")


def board(lines):
    cameras = instructions(lines)
    return {
        f"{n}_{line['who']}": {
            "原话": line["say"],
            "潜台词": line["play"],
            "摄影": camera,
        }
        for n, (line, camera) in enumerate(zip(lines, cameras, strict=True), 1)
    }


def assign(info, lines):
    """让反应依照终稿。早期大纲中的样例对白、假设镜序不再参与选角。"""
    treatment = info["人物与结构"]
    info["人物与结构"] = {k: treatment[k] for k in ("cast", "world") if k in treatment}
    for key in ("当前目的", "已有对白"):
        info.pop(key, None)
    info["表演任务"] = board(lines)
    info["仅返回以下键"] = list(info["表演任务"])
    return SCENE


def join(result, lines, tasks):
    if not isinstance(result, dict) or set(result) != set(tasks):
        raise ValueError(
            "表演任务须逐字使用这些键，不能漏镜或更换人员：" + "、".join(tasks)
        )
    rows = []
    for key, master in zip(tasks, lines, strict=True):
        row = result[key]
        if not isinstance(row, dict):
            raise ValueError(f"{key} 须填写完整表演卡")
        if any(k in row for k in ("who", "say", "ids", "actor", "speaker")):
            raise ValueError(f"{key} 不能返回角色或台词等已锁定字段，只填写表演卡")
        for name in FIELDS:
            if not isinstance(row.get(name), str) or not row[name].strip():
                raise ValueError(f"{key} 缺少表演字段 {name}")
        rows.append(
            {k: row[k] for k in FIELDS}
            | {
                "camera": tasks[key]["摄影"],
                "who": master["who"],
                "say": master["say"],
                "ids": list(master["ids"]),
            }
        )
    return {"shots": rows}
