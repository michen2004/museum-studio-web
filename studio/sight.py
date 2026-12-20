"""在配音定稿后按原图定位，每一镜独立看样片再决定是否放行。"""

import re

import numpy as np

from . import atlas, folio
from .settings import Blocked, save

DIRECT = (
    "你是纪录片摄影指导，按给定顺序观察所有候选图，为这句最终旁白选择看得见的核心证据。"
    "实物可见的姿势、零件、纹样用细节；必须框全所指部位，按图中实际位置，人物自身左右与观看者左右要分清。"
    "部位分散、观察整个器物或双侧对比选全貌。谈文字本身选铭文，同时从器形转入文字选对读。"
    "涉及年代、人物、事件、因果、发掘或解释选史事，需在画面印出支持这句的馆藏事实。"
    "照片或拓片不是古代情景。不要把图版当成实物局部。"
    "target必须是旁白中原样连续的2至14字，有具体意义且适合用作小标题，不要任何标点或代词。"
    "优先选具体名词或行动，不要半句话或抽象判断。放大成对部位的一个典型局部时只框一边，另侧保留在全貌。"
    "id从挂接事实中选最能支持核心陈述的一条，若纯设问可空。"
    "仅返回一个对象，box只在细节时必填，从原图左上角起的千分比坐标，先左上后右下。"
    '{"type":"全貌/细节/对读/铭文/史事","image":"P1","box":[100,100,300,480],"id":"事实编号","target":"原词"}'
)
CHECK = (
    "独立核对真实样片与给出的旁白。实物观察必须确实看到被讲的核心部位，左右按器物或人本身。"
    "如果有局部放大，检查放大的内容而非只看旁边全貌。若讲多处，允许用两张全景同时展示。"
    "如果谈铭文，检查画面是否展示铭文资料并标清类型。史事与解释可用实物或图版配对应的已核准文字依据，"
    "不要求模拟事件，不要求看清古文字逐字含义，也不把图版说成原物的照片。设问与转场可用相关全貌。"
    "主体、局部、证据对错或内容无关必须退回；只评价本镜核心内容的匹配，给出看见的具体内容或退回原因。"
    '仅返回{"ok":true或false,"why":"画面实际上展示什么，为什么匹配或不匹配"}。'
)


def box_ok(box):
    return (
        isinstance(box, list)
        and len(box) == 4
        and all(type(v) in (int, float) and 0 <= v <= 1000 for v in box)
        and 35 <= box[2] - box[0] <= 930
        and 35 <= box[3] - box[1] <= 930
    )


def layout(raw, line, photos, docs, facts, n, trial=0):
    target = raw.get("target")
    mode = raw.get("type")
    if isinstance(target, str) and target not in line:
        # 模型可能把原文与解说合成短语。仅取能在两者中逐字定位的连续内容。
        tokens = [
            target[i : i + j]
            for j in range(min(14, len(target)), 1, -1)
            for i in range(min(70, len(target)) - j + 1)
            if target[i : i + j] in line and re.fullmatch(r"[\w·]+", target[i : i + j])
        ]
        target = next(
            (
                word
                for word in tokens
                if word not in ("这个", "原来", "我们", "它的", "他们", "一个", "什么")
            ),
            None,
        )
    if (
        not isinstance(target, str)
        or target not in line
        or not re.fullmatch(r"[\w·]{2,14}", target)
        or mode not in ("全貌", "细节", "对读", "铭文", "史事")
    ):
        raise ValueError("请选择旁白中原有的具体连续词语，按指定类型选图")
    pic = raw.get("image")
    if not isinstance(pic, str) or pic not in photos + docs:
        raise ValueError("只从候选实物与铭文图中选择现有编号")
    photo = pic if pic in photos else photos[0]
    doc = pic if pic in docs else (docs[n % len(docs)] if docs else None)
    fid = raw.get("id")
    if not isinstance(fid, str) or fid not in facts:
        fid = next(iter(facts), "") if len(facts) == 1 else ""
    if mode in ("史事", "铭文") and facts and not fid:
        raise ValueError("请从挂接事实选择一个对应依据编号")
    match = dict(
        target=target,
        type=mode,
        image=photo,
        other=None,
        box=[],
        claim="",
        fact="",
        reverse=bool(n % 2),
    )
    if (
        n == 1
        and trial == 0
        and mode in ("全貌", "对读")
        and len(photos) > 1
        and doc
        and re.search("铭|文|字|刻", line)
    ):
        match.update(
            layout="三图对读", other=next(k for k in photos if k != photo), document=doc
        )
    elif mode == "细节":
        if not box_ok(raw.get("box")) or pic not in photos:
            raise ValueError("局部需从实物摄影中选取并给出合理的千分坐标")
        match.update(layout="局部对读", box=raw["box"])
    elif mode == "全貌" and len(photos) > 1 and trial < 2:
        match.update(layout="视角对照", other=next(k for k in photos if k != photo))
    elif mode == "对读" and doc:
        match.update(layout="器与铭", other=doc)
    else:
        if doc and (
            mode == "铭文"
            or (
                mode == "史事"
                and (pic in docs or re.search(r"铭文|铭刻|刻下|铸下|器内", line))
            )
        ):
            match.update(image=doc)
        claim = facts.get(fid, "")
        if len(claim) > 87:
            raise ValueError("请选择更短的单条事实以便完整排版")
        match.update(layout="史料对读" if claim else "藏品全貌", fact=fid, claim=claim)
        if (
            doc
            and match["image"] == doc
            and 0 < len(claim) <= 44
            and (n % 3 == 0 or trial == 1)
        ):
            match.update(layout="图文互证", image=photos[n % len(photos)], other=doc)
    return match


def arrange(plan, pack, folder, log, strict=False):
    entries = pack["gallery"]
    pictures = [atlas.plate(folder, r) for r in entries]
    photos = [r["id"] for r in entries if r["kind"] == atlas.PHOTO]
    docs = [r["id"] for r in entries if r["kind"].startswith("铭文")]
    official = {f["id"]: f["claim"] for f in pack["approved"]}
    shots = plan["shots"]
    if not photos or (strict and len(photos) < 2):
        raise Blocked("缺少足够的原件视角")
    from .view_promises import check as check_views, opening
    conflicts=check_views(["".join(l["text"] for l in s["lines"]) for s in shots],entries)
    if conflicts:
        raise Blocked(f"第{conflicts[0]['index']}镜" + conflicts[0]["reason"])
    log("review", f"摄影指导逐句定位，独立看图核对 {len(shots)} 镜真实构图")

    def direct(s, last):
        n = s["index"]
        line = s["lines"][0]["text"]
        facts = {k: official[k] for k in s["evidence"] if k in official}
        context = {
            "旁白": line,
            "位置": "开篇，优先交代全貌或实物与文字对读"
            if n == 1
            else "结尾，优先回到实物与证据"
            if n == len(shots)
            else "按核心内容取景",
            "挂接事实": facts,
            "按顺序的图像": [[v["id"], v["kind"], v["view"]] for v in entries],
        }
        if last:
            context["前镜画面"] = last
            context["变化"] = (
                "请避免照搬上一镜的图片和构图；有充分依据时换角度，讲文字时从实物转到图版。"
            )
        result = dict(index=n, line=line, attempts=[], ok=False)
        for trial in range(4):
            raw = atlas.vision(DIRECT, context, pictures, 480)
            event = {"selection": raw}
            result["attempts"].append(event)
            try:
                m = layout(raw, line, photos, docs, facts, n, trial)
                m = opening(m, s, plan, photos)
                if m["box"]:
                    x0, y0, x1, y1 = m["box"]
                    if (x1 - x0) * (y1 - y0) > 265000 or max(x1 - x0, y1 - y0) > 675:
                        raise ValueError(
                            "取景范围过宽。请仅框单个可见局部；若必须同时比较两边，请改用全貌对照。"
                        )
                if (
                    m["type"] in ("对读", "铭文")
                    and len(docs) >= 2
                    and (
                        ("拓片" in line and ("图版" in line or "释文" in line))
                        or ("并排" in line and "铭文" in line)
                    )
                ):
                    m.update(
                        layout="字形对读",
                        image=docs[0],
                        other=docs[1],
                        document=None,
                        claim="",
                        fact="",
                    )
                if (
                    last
                    and m["layout"] == last["layout"]
                    and m["image"] == last["image"]
                    and m.get("other") == last.get("other")
                ):
                    if m["layout"] == "器与铭" and len(photos) > 1:
                        m["image"] = next(v for v in photos if v != last["image"])
                    elif m["layout"] == "视角对照":
                        m["image"], m["other"] = m["other"], m["image"]
                    elif m["layout"] == "史料对读":
                        m["reverse"] = not last.get("reverse", False)
                    elif m["box"] and m["box"] == last.get("box") and trial < 3:
                        raise ValueError(
                            "局部与前镜完全相同，请重新定位正在讲的新部位，或换一个实物角度"
                        )
                if (
                    m.get("layout") == "器与铭"
                    and last
                    and m["image"] == last["image"]
                    and len(docs) > 1
                    and m["other"] == last["other"]
                    and not re.search("拓片|释文", line)
                ):
                    m["other"] = next(v for v in docs if v != last["other"])
            except ValueError as e:
                event["reason"] = context["重选要求"] = str(e)
                continue
            event["match"] = m
            sample = folio.draw(plan, {**s, "match": m}, 0.5, pack, folder)
            preview = [sample]
            if m["box"]:
                preview.append(folio.draw(plan, {**s, "match": m}, 1, pack, folder))
            verdict = atlas.vision(
                CHECK,
                {
                    "旁白": line,
                    "实物名称": pack["title"],
                    "图中核准文字": m["claim"],
                    "检查范围": "中帧和落幅" if m["box"] else "中帧",
                },
                preview,
                480,
            )
            event["review"] = verdict
            reason = verdict.get("why")
            if (
                verdict.get("ok") is True
                and isinstance(reason, str)
                and len(reason.strip()) >= 6
            ):
                result.update(ok=True, match=m, why=reason[:260])
                break
            context["上次被退回"] = [m, str(reason)[:182]]
            context["重选要求"] = (
                "按反馈纠正目标和取景。局部不确定时用能看清该部位的全貌；史事选对应事实配图。"
            )
        return result

    rows = []
    for shot in shots:
        result = direct(shot, rows[-1].get("match") if rows else None)
        rows.append(result)
        log(
            "review",
            f"第{result['index']}镜 "
            + (
                result["match"]["layout"] + " · " + result["match"]["target"] + " 通过"
                if result["ok"]
                else "构图未通过"
            ),
        )
        save(folder / "alignment.json", rows)
    save(folder / "alignment.json", rows)
    used = set()
    for s, r in zip(shots, rows, strict=True):
        if not r["ok"]:
            raise Blocked(
                f"第{r['index']}镜多次自动重新取景后仍与旁白不符，保留审片记录"
            )
        m = s["match"] = r["match"]
        used.update((m["image"], m["other"]))
        s.update(
            view=m["layout"],
            label=m["target"],
            frame=f"{m['layout']} · {m['target']}",
            action=r["why"],
            camera="原图与放大框联动" if m["box"] else "保持原图比例，缓推或拉远",
        )
    if strict and len(used.intersection(photos)) < 2:
        raise Blocked("终稿实际采用的实物视角不足两个")
    plan["review"]["alignment"] = [
        {k: v for k, v in r.items() if k != "attempts"} | {"tries": len(r["attempts"])}
        for r in rows
    ]
    plan["review"]["writing"]["views"] = [r["match"]["layout"] for r in rows]


def verify(path, plan, pack, folder):
    import cv2

    cap = cv2.VideoCapture(str(path))
    result = []
    try:
        for shot, review in zip(
            plan["shots"], plan["review"]["alignment"], strict=True
        ):
            if (
                review.get("ok") is not True
                or review["line"] != shot["lines"][0]["text"]
                or review["match"] != shot["match"]
                or review["index"] != shot["index"]
            ):
                raise Blocked("待发布分镜与视听审片记录不一致")
            errors = []
            for j in (0, 2 * (shot["frames"] // 4), shot["frames"] - 2):
                cap.set(cv2.CAP_PROP_POS_FRAMES, shot["start"] + j)
                ok, frame = cap.read()
                if not ok:
                    raise Blocked("解码核验帧失败")
                expected = folio.draw(
                    plan, shot, (j - j % 2) / max(1, shot["frames"] - 2), pack, folder
                )
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

                def small(x):
                    return cv2.resize(x[:610], (320, 152), interpolation=cv2.INTER_AREA)

                delta = cv2.absdiff(small(np.asarray(expected)), small(rgb)).mean()
                if not np.isfinite(delta) or delta > 8:
                    raise Blocked(f"第{shot['index']}镜编码内容与已核构图不符")
                errors.append(round(float(delta), 3))
            result.append(dict(index=shot["index"], mae=errors))
    finally:
        cap.release()
    return result
