"""短篇解说在同一上下文写出整篇，不把重复的分幕提纲直接当口播。"""

import re

from .curated import beat
from .models import ShotText
from .settings import Blocked, save

TONE = ("平静", "好奇", "轻快", "紧张", "低声", "感慨", "坚定")


def compose_sequence(brief, b, p, a, folder, select_visual):
    from .claim_limits import roles
    from .radio import narration

    lines, title = narration(brief, b.duration, a, folder)
    count = len(lines)
    # 先核定整篇的认知增量，再逐镜落下动作。不要求一个事实只能出现一次。
    facts = {f["id"]: f["kind"] for f in p["approved"]}
    note = ""
    for trial in range(3):
        raw = a.ask(
            "解说分镜编排",
            "按逐镜口播，每句设计一组画面，严格依照给定镜号。口播已经确定，不得输出台词。每个镜头挂接支持本句的全部必要证据。"
            "导演约定不是史料！标题、构图和解说只呈现已被命题明说的部件。活动不能擅写成转动或滑动。不得编造接合处、朝向或身体姿势。"
            "可以建立图示对照，只改一个变量，明说是假想，禁止补造原件形制。不要每幕都开场或重复答案。"
            "镜头内明确轮廓、高光或视线怎样变化，视线离开某物时交代如何接到下镜。"
            "事实限于命题。限制只用作禁区。禁止画出史料未说的暗孔、缝隙、轴、机关、流速、方向角、加工过程或实际效果。"
            "引用同类材料时必须指明不同对象。光、箭头、剖示须标明是说明图。不得用图示假设证明史实。"
            "结尾回应每项分问，让观众回到第一眼看见的细节，最后一句有余味。"
            '输出 {"method":"视觉策略","followup":"一个延伸问题","acts":["起","承","转","合"],'
            '"shots":[{"n":1,"name":"镜名","ids":["编号"],"frame":"具体起幅","action":"起点到变化到落点",'
            '"camera":"景别及运镜","sound":"环境声或静默","tone":"语气"}]}。'
            "严格按指定镜数，按镜号顺序逐条给出，镜名2至10字，最后一项从给定语气中选择。",
            dict(
                brief,
                逐镜口播=dict(enumerate(lines, 1)),
                镜数=count,
                秒数=b.duration,
                语气=TONE,
                分类=facts,
                依据范围=roles(brief["命题"]),
                上次问题=note,
            ),
            min(7700, count * 220 + 600),
            True,
        )
        try:
            rows = raw["shots"]
            if not isinstance(rows, list) or len(rows) != count:
                raise ValueError(f"应严格提供{count}镜")
            if not isinstance(raw.get("acts"), list) or len(raw["acts"]) != 4:
                raise ValueError("请返回四幕标题")
            raw["title"] = title
            cues = []
            spoken = set()
            for i, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise TypeError("每个镜头为一个JSON对象")
                if row.get("n") != i + 1:
                    raise ValueError("请检查是否逐项对齐镜号")
                label, ids, frame, action, camera = (
                    row[k] for k in ("name", "ids", "frame", "action", "camera")
                )
                line = lines[i]
                sound = row.get("sound") or "环境底声"
                tone = row.get("tone")
                if (
                    not isinstance(ids, list)
                    or not ids
                    or not all(isinstance(z, str) and z in facts for z in ids)
                ):
                    raise ValueError(f"第{i + 1}镜引用编号有误，须以数组给出")
                ids = list(dict.fromkeys(ids))
                words = re.sub(r"[^\u4e00-\u9fff0-9]", "", line)
                if (
                    len(words) < 6
                    or len(line) > 41
                    or re.search(r"[a-zA-Z（）()]", line)
                    or words in spoken
                ):
                    raise ValueError(
                        f"第{i + 1}镜「{line[:42]}」口播字数、重复或含非口语成分，逐句检查"
                    )
                spoken.add(words)
                kinds = {facts[z] for z in ids}
                kind = next(
                    (k for k in ("对照", "原理", "观察", "待考") if k in kinds), "史实"
                )
                visual, motif = select_visual(
                    brief["style"], p, ids, kind, folder, i * 4 // len(rows), i
                )
                tone = tone if tone in TONE else "平静"
                ShotText(
                    label=label,
                    kind=kind,
                    evidence=ids,
                    speaker="旁白",
                    tone=tone,
                    line=line,
                    frame=frame,
                    action=action,
                    camera=camera,
                    sound=sound,
                    visual=visual,
                    motif=motif,
                )
                cues.append(
                    beat(
                        label,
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
                    )
                )
            save(
                folder / "treatment.json",
                {k: v for k, v in raw.items() if k != "shots"},
            )
            return raw["title"].strip(), cues, "新写四幕"
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            note = str(exc)[:158]
            save(folder / f"shape-{trial}.json", {"reason": note, "draft": raw})
            a.log("write", "复写全篇 · " + note[:70])
    raise Blocked("解说稿结构未通过 · " + note)
