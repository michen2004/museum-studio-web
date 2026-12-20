"""不依赖模型的终稿反查。检测结果送回编剧，不能作为新增事实。"""

import re
from difflib import SequenceMatcher

from . import voice_edit
from .settings import Blocked

# 仅处理常见却可能改变实物形制或动作机理的高风险词，不试图代替逐镜语义审核。
DETAILS = re.compile(
    r"接合处|接缝|咬合处|衔接处|连接处|接口|卡口|焊缝|开孔|小孔|暗孔|气孔|铆钉|空隙|缝隙|"
    r"转轴|滑轨|导轨|活页|铰链|榫头|凹槽|卡槽|凸起|倒钩|齿轮|螺纹|"
    r"(?:右臂|左臂|手臂|袖口)(?:自然)?(?:下垂|垂下|上举|弯折|托住|平伸)|"
    r"(?:灯罩|盖子|部件|机件|铸件|把手|摇柄|器盖)(?:可|能|可以|缓慢|慢慢)?(?:转动|旋转|滑动|拧动)|"
    r"逆时针|顺时针|严丝合缝"
)
NEGATION = re.compile(
    r"(不等于|未必有|不能推断|并不意味|无从判断|不能断言|不能证明|不画|禁止|未说明|不显示|不描画|未标示)[^。，；！？]{0,10}$"
)


def spoken_text(line, speaker):
    # 说话人是分栏元数据，不能进入录音。保留“娘，你来听”一类真实称呼。
    return re.sub(r"^\s*" + re.escape(speaker) + r"\s*[:：]\s*", "", line).strip()


def issues(shots, pack, *, title=""):
    facts = {r["id"]: r["claim"] for r in pack["approved"]}
    warnings = voice_edit.for_shots(shots, facts, pack.get("title", ""))
    if pack.get("case") == "jar":
        from .explain import model_issues
        from .cutlogic import split_values
        warnings.extend(split_values(["".join(l["text"] for l in s.get("lines", [])) for s in shots]))

        warnings.extend(
            model_issues(
                ["".join(l["text"] for l in s.get("lines", [])) for s in shots], facts
            )
        )
    earlier = []
    for i, s in enumerate(shots, 1):
        if s.get("visual") == "credit" or not s.get("lines"):
            continue
        row = s["lines"][0]
        line = row["text"]
        if spoken_text(line, row["speaker"]) != line:
            warnings.append(f"第{i}镜口播包含角色标签")
        if not s.get("actor") and not s.get("plate") and s["kind"] != "演绎":
            words = "".join(facts.get(n, "") for n in s["evidence"])
            fields = [
                s.get(k, "") for k in ("label", "action", "frame", "camera", "caption")
            ]
            for value in [line, *fields]:
                for match in DETAILS.finditer(value):
                    term = match.group()
                    if term not in words and not NEGATION.search(
                        value[: match.start()]
                    ):
                        warnings.append(
                            f"第{i}镜未证实「{term}」，同步修正镜名、口播、画面和动作"
                        )
            new = re.sub(r"[^\u4e00-\u9fff0-9]", "", line)
            for n, old in earlier[-4:]:
                match = SequenceMatcher(
                    None, new, old, autojunk=False
                ).find_longest_match()
                if match.size >= 8 and (
                    match.size >= 12 or match.size >= 0.35 * min(len(new), len(old))
                ):
                    shared = new[match.a : match.a + match.size]
                    if shared not in pack.get("title", ""):
                        warnings.append(
                            f"第{n}、{i}镜重复了「{shared}」，保留一次完整结论"
                        )
            earlier.append((i, new))
    if title:
        for word in DETAILS.findall(title):
            if not any(word in x for x in facts.values()):
                warnings.append(f"片名使用未证实的「{word}」，须改片名")
    return list(dict.fromkeys(warnings))


def plan_pauses(shots, duration):
    """将多余时间均摊为观察停顿，短台词不独占长镜。帧边界仍由 timeline 统一取整。"""
    from .narration_track import before_cut

    if not shots or not all(
        len(s.get("lines", ())) == 1 and s["lines"][0]["speaker"] == "旁白"
        for s in shots
    ):
        return
    weights = before_cut(shots, duration)
    if not weights:
        return
    slack = (duration - sum(weights)) / len(weights)
    if slack < -0.75:
        raise Blocked("口播过长，需要压缩台词后重新审校。")
    for s, spoken in zip(shots, weights):
        s["seconds"] = max(2.8, spoken + slack)
