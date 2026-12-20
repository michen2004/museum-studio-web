"""按实际定稿重新定位重音。不会修改已经过审的台词和镜头内容。"""

import re

from .settings import save

MARK = re.compile(r"[“「‘『《\"]([^”」’』》\"\n]{1,30})[”」’』》\"]")


def mismatch(tone, line):
    return any(w not in line for w in MARK.findall(tone))


def direct(shots, agent, folder):
    todo = {}
    for i, s in enumerate(shots, 1):
        if len(s["lines"]) != 1 or s.get("plate") or s.get("lock"):
            continue
        phrase = s["lines"][0]
        if phrase.pop("retime", False) or mismatch(phrase["tone"], phrase["text"]):
            todo[i] = [
                phrase["speaker"],
                phrase["text"],
                s.get("emotion", ""),
                s.get("action", ""),
            ]
    if not todo:
        return
    revised = []
    raw = agent.ask(
        "定稿表演指导",
        "台词已通过独立审核，禁止改字。只安排声音的动作和气口。给每句一个含蓄的读法，"
        "说明强弱或节奏如何改变；重音必须是台词里的连续原词，指示不得添加不在原句内的引文。"
        '返回 {"lines":[[镜号,"原句内的一至六字","具体语气"]] }，每个镜号仅一次。',
        todo,
        min(3200, len(todo) * 140 + 360),
    )
    data = raw.get("lines")
    for i, (speaker, text, _, _) in todo.items():
        choices = [
            r
            for r in (data if isinstance(data, list) else [])
            if isinstance(r, list)
            and len(r) == 3
            and r[0] == i
            and isinstance(r[1], str)
            and r[1] in text
            and 1 <= len(r[1]) <= 6
            and isinstance(r[2], str)
            and 4 <= len(r[2]) <= 50
            and not mismatch(r[2], text)
        ]
        if len(choices) == 1:
            _, token, instruction = choices[0]
            tone = f"“{token}”稍重，{instruction.rstrip('。')}"
            source = "表演指导"
        else:
            tone = (
                "放慢收尾，重音留在疑问处"
                if text.endswith(("？", "?"))
                else "吐字轻而清楚，末句自然收声"
            )
            source = "中性读法"
        phrase = shots[i - 1]["lines"][0]
        revised.append(
            {
                "index": i,
                "speaker": speaker,
                "line": text,
                "previous": phrase["tone"],
                "tone": tone,
                "source": source,
            }
        )
        phrase["tone"] = tone
    save(folder / "performance.json", revised)
