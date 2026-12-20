"""跨机构核对。目录仅用于定位，逐字引用由程序从正文提取。"""

import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

from . import discovery as cat
from .relations import RULES
from .settings import Blocked


def normalized(text):
    return re.sub(r"[\W_]", "", text).lower()


def mirror(a, b):
    a, b = normalized(a), normalized(b)
    if not a or not b:
        return True
    pairs = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(x.size for x in pairs if x.size >= 9) / min(len(a), len(b)) >= 0.80


def search_terms(primary, text, query):
    title = cat.clean(primary["name"])
    short = title.replace("青铜", "")
    terms = [query, title]
    # 造型、材料与器类有时按不同次序命名，只有主文也采用该名称才查找异名。
    parts = re.fullmatch(r"(.{1,4})形(陶|瓷|玉|青铜|铜)(.{1,2})", title)
    if parts:
        alias = parts[2] + parts[1] + parts[3]
        if alias in text:
            terms.append(alias)
    # 仅作为检索线索。大小器并存时绝不能无条件互相代用。
    if len(short) >= 2:
        lead = re.match(
            r"^([大小]?" + re.escape(short) + r")(?=系|是|又称|为|，|。)", text
        )
        if lead:
            terms.append(lead[1])
    if len(short) >= 4 or (len(short)>=2 and "青铜" in title and re.match(r"^[\u3400-\u9fff]+$",short)):
        terms.append(short)
        if short.endswith("方鼎") and len(short)>3:
            terms.append(short[:-2]+"鼎")
    return list(dict.fromkeys(terms))


def collect(primary, text, report, log):
    """即使用户指定主藏馆，也查找其他机构发布的同名条目。"""
    terms = search_terms(primary, text, report["query"])
    report["search_terms"] = terms
    sites = [s for s in cat.NAMES if cat.NAMES[s] != primary["publisher"]]
    seen = {c["site"]: c for c in report["catalogs"]}

    def find(site):
        for j, term in enumerate(terms[:4]):
            item = seen.get(cat.NAMES[site]) if not j else None
            item = item or cat.lookup(site, term)
            if item["matches"]:
                break
        return site, item

    log("source", "查找其他机构的同件资料，核对正文与来源")
    results = []
    reports = report.setdefault("additional", [])
    with ThreadPoolExecutor(max_workers=2) as pool:
        for site, item in pool.map(find, sites):
            if item not in report["catalogs"]:
                report["catalogs"].append(item)
            rec = {"publisher": cat.NAMES[site], "status": item.get("status", "未命中")}
            reports.append(rec)
            if len(item["matches"]) != 1:
                if item["matches"]:
                    rec["status"] = "同名多件，不能旁证"
                elif item.get("status") == "已检索":
                    rec["status"] = "无同名条目"
                continue
            url, title = next(iter(item["matches"].items()))
            try:
                meta, body = cat.article(site, title, url)
            except (Blocked, ValueError, OSError):
                rec["status"] = "正文无法核实"
                continue
            rec["url"] = url
            if (
                meta["publisher"] == primary["publisher"]
                or meta["sha256"] == primary["sha256"]
                or mirror(text, body)
            ):
                rec["status"] = "相同来源或正文高度重合，未重复计数"
                continue
            rec["status"] = "待核对是否同件"
            results.append((meta, body))
    return results


def grade(rows):
    statuses = {r["status"] for r in rows}
    for status in ("冲突", "完整支持", "部分支持", "支持"):
        if status in statuses:
            return "旧版未分级" if status == "支持" else status
    return "单一来源"


def missing_limits(claim, quote):
    """拦住常见的范围扩张。术语可以等价，部位或工艺不能凭常识补出。"""
    missing = []
    for term, pattern in [
        ("下部", r"下部|下方|下端|之下|下段|下侧|下沿"),
        ("上部", r"上部|上方|上端|上段|上侧|上沿"),
        ("内底", r"内底|底内|内侧底部|内壁底部"),
        ("腹内壁", r"腹内壁|腹部内侧|腹壁内侧|腹部内壁"),
        ("铸", "铸|鑄|浇注"),
        ("刻", "刻|雕|镌"),
        ("浮雕", "浮雕"),
    ]:
        if term in claim and not re.search(pattern, quote):
            missing.append(term)
    for value in re.findall(r"\d+(?:\.\d+)?(?:行|字|年|月|日)", claim):
        if not re.search(r"(?<!\d)" + re.escape(value), quote):
            missing.append(value)
    return missing


def shared_detail(claim, quote):
    # 从原命题删去精度和工艺，只有降级后的部位和对象在引文中仍然共同出现才算交集。
    for area, variants in [
        ("口沿", r"(?:器?口缘|口沿)"),
        ("内底", r"(?:内底部?|底内侧)"),
        ("内壁", r"(?:腹部?内壁|内壁)"),
        ("腹部", r"(?:腹部|腹壁)"),
    ]:
        a = re.search(variants, claim)
        b = re.search(variants, quote)
        if not a or not b:
            continue
        left, right = [
            re.split("[，。；、]", s[pos.end() :])[0]
            for s, pos in ((claim, a), (quote, b))
        ]
        if re.search("未|非|无|不|没有|可能|或许", left + right):
            continue
        for feature in re.findall(r"铭文|题记|[一-鿿]{1,5}纹", left):
            feature = re.split(r"饰|一周|一圈|有", feature)[-1]
            if len(feature) >= 2 and feature in right:
                return area + "有" + feature
    return ""


def scope_check(agent, claim, quote, initial, reason="", title=""):
    gaps = missing_limits(claim, quote)
    shared = shared_detail(claim, quote) if gaps else ""
    followup = ""
    for _ in range(3):
        result = agent.ask(
            "限定范围复判员",
            RULES
            + "独立判断这句引文支持命题的哪些部分。拆开各项限定。区分位置与工艺、泛称与具体人名、"
            "总数与排列、记录与实际事件。单有铭文不推出铸或刻。逐个核对部位层级，数量单位可等价换算。"
            "可使用已核同件的第二正文标题消解器名和省略的主语，不能借标题补充其他细节。不得借助主文、常识或其他句子。若只同一对象而无实质共有属性则未覆盖。"
            "先判断共有信息，再检查剩余限定。引文说某处有装饰或文字，但没说明具体工艺或更小部位，"
            "判部分支持。某部位的下部仍属于该部位，不等于其下方。只有两种说法不可能同时成立才判冲突。"
            '只输出 {"status":"完整支持/部分支持/未覆盖/冲突","covered":"双方都明说的最小交集","missing":"未得到证明的具体限定","why":"判断理由"}。'
            "完整支持必须无缺项；部分支持必须同时写出交集和缺项。没有内容的字段用空字符串。",
            {
                "命题": claim,
                "引文": quote,
                "需核查的限定": gaps,
                "已核同件的文章标题": title,
                "可核查的共同信息": shared,
                "补审要求": followup,
            },
            550,
        )
        if not isinstance(result, dict) or not all(
            isinstance(result.get(k), str)
            for k in ("status", "covered", "missing", "why")
        ):
            continue
        status, covered, missing, why = (
            result[k].strip() for k in ("status", "covered", "missing", "why")
        )
        if not why or status not in ("完整支持", "部分支持", "未覆盖", "冲突"):
            continue
        if shared and status == "未覆盖":
            return (
                "部分支持",
                shared,
                "、".join(gaps),
                "部位和对象相同，精确限定尚无旁证",
            )
        if status in ("未覆盖", "冲突"):
            return status, "", missing, why
        if not covered or covered in ("无", "无交集"):
            continue
        if missing in ("无", "无缺项", "无缺失"):
            missing = ""
        if gaps and not missing:
            missing = "；".join(
                filter(None, [missing, "未能直接核对" + "、".join(gaps)])
            )
        if missing:
            if gaps and any(term in covered for term in gaps):
                if shared:
                    return "部分支持", shared, missing, "共有信息不包含未证限定"
                # 不把含未证限定的复述当成交集。
                followup = "交集里不能含未证限定，请只保留引文明确提供的部分，若无实质交集返回未覆盖。"
                continue
            return (
                "部分支持",
                covered,
                missing,
                why if status == "部分支持" else "原句不足以证明所有限定",
            )
        if status == "完整支持" and initial != "部分支持":
            return status, covered, "", why
        if status == "完整支持" and initial == "部分支持":
            # 两次判定不一致，不能靠复判自动抬高支持程度。
            followup = (
                "初核只确认了部分信息，请逐项核对其指出的缺口，明确给出共有信息和未证限定，不能合并成完整支持。"
                + reason
            )
    raise Blocked("限定范围复判不完整，不能标记为多源支持。")


def one_claim(agent, claim, lines):
    """同一命题单独询问。未覆盖也必须给出明确结论，不从缺项推断。"""
    for attempt in range(3):
        reply = agent.ask(
            "跨馆逐条补审员",
            "两份档案已经确认同件。请只看第二份的编号原文，检查给定的一项陈述。"
            "所有限定均能由同一句证明才算完整支持。仅说明其中部分属性属部分支持，列出缺项。"
            "没谈及这一属性为未覆盖。只有互相排斥的具体记载才是冲突。"
            '只输出一个JSON对象，格式为 {"status":"判定词","line":数字,"why":"简短理由"}。'
            "判定词只选四者之一：完整支持、部分支持、未覆盖、冲突。未覆盖的句号填0，其余填实际序号。"
            + ("不要重复解释，只填三个字段，理由不超过40字。" if attempt else ""),
            {"命题": claim, "第二份原文": lines},
            450,
        )
        if not isinstance(reply, dict):
            continue
        status, num, why = reply.get("status"), str(reply.get("line")), reply.get("why")
        if (
            status in ("完整支持", "部分支持", "未覆盖", "冲突")
            and (num == "0" if status == "未覆盖" else num in lines)
            and isinstance(why, str)
            and why.strip()
        ):
            return [status, num, why]
    raise Blocked("跨馆逐条补审未取得有效结论，停止入库。")


def count_disputes(a,b):
    """同件前提下，只比较原句明确给出的铭文字数。不同释读均不能静默合并。"""
    def values(text):
        out={}
        for part in re.split(r"[；。！？\n]",text):
            if "铭文" not in part:
                continue
            for raw in re.findall(r"铭文[^，。；]{0,24}?(\d{1,4})\s*字",part):
                out[int(raw)]=part[:340]
        return out
    first,second=values(a),values(b)
    if first and second and first.keys()!=second.keys():
        return [dict(field="铭文字数",primary=first,other=second)]
    return []


def compare(pack, primary_text, extras, agent, log):
    facts = {
        x["id"]: {"命题": x["claim"], "原文": x["quote"]} for x in pack["approved"]
    }
    if not facts:
        return
    report = pack["research"]
    evidence = report.setdefault("corroboration", {})
    for meta, body in extras:
        lines = {
            str(i): s
            for i, s in enumerate(
                (p for p in re.split(r"(?<=[。！？；])", body[:4500]) if p.strip()), 1
            )
        }
        record = next(r for r in report["additional"] if r.get("url") == meta["url"])
        for _ in range(3):
            result = agent.ask(
                "馆藏身份比对员",
                "请判断两篇正文是否介绍同一件文物，不得仅凭同名或同类认定。需至少两个可以核对的共同特征。"
                "明确转引判同源。仅输出JSON对象。identity的取值为同件、不明、同源之一。"
                "why写清共同特征。match必须从第二正文的实际数字键选择两个不同编号。"
                '返回格式 {"identity":"同件","why":"说明两处共同特征","match":[1,2]}。',
                {
                    "主文题名": pack["title"],
                    "主文": primary_text[:1800],
                    "另文题名": meta["name"],
                    "第二正文": lines,
                    "可选编号": list(lines),
                },
                650,
            )
            status = result.get("identity")
            match = result.get("match", [])
            if status in ("不明", "同源"):
                break
            if (
                status == "同件"
                and isinstance(result.get("why"), str)
                and len(result["why"]) >= 6
                and isinstance(match, list)
                and len({str(k) for k in match if str(k) in lines}) >= 2
            ):
                break
        else:
            raise Blocked("跨馆身份核对未完成，不能判断是否同件。")
        record.update(status=status, reason=str(result.get("why", ""))[:220])
        if status != "同件":
            continue
        discrepancies=count_disputes(primary_text,body)
        if discrepancies:
            report.setdefault("disputes",[]).extend(dict(d,source=meta) for d in discrepancies)
            log("source","两份原文的铭文字数有异，暂缓该数字，其他事实分别审查")
        record["matching_quotes"] = [lines[str(k)] for k in match if str(k) in lines][
            :2
        ]
        rows = {}
        for start in range(0, len(facts), 4):
            batch = {k: facts[k]["命题"] for k in list(facts)[start : start + 4]}
            if len(lines) <= 4 and len(facts) > 4:
                log("review", "第二份资料篇幅短，逐项核对每个命题")
                for fid, claim in batch.items():
                    rows[fid] = one_claim(agent, claim, lines)
                continue
            feedback = ""
            for _ in range(2):
                res = agent.ask(
                    "跨馆史料核对员",
                    RULES + "仅根据第二正文核对每个命题的全部细节。有明确矛盾才标冲突，"
                    "只证明部分细节就标部分支持并指出具体缺项。完全没涉及或只提到同一对象才标未覆盖。先换算同义计量，例如一对与两只等价。"
                    "缺一个属性绝不是冲突。冲突必须说明针对同一属性互相排斥的两个取值。"
                    "返回一个扁平JSON对象。用下面实际的命题编号作键，值为三个元素的数组。"
                    '格式 ["完整支持",2,"理由"] 或 ["部分支持",2,"共有信息和缺少的细节"] 或 ["冲突",1,"理由"] 或 ["未覆盖",0,"未涉及"]。'
                    "数字只能是第二正文中直接支持或反驳命题的句子编号，理由限35字。"
                    "必须且仅包含这些键：" + "、".join(batch),
                    {"命题": batch, "第二正文": lines, "上次问题": feedback},
                    980,
                )
                if (
                    isinstance(res, dict)
                    and set(res) == set(batch)
                    and all(
                        isinstance(v, list)
                        and len(v) == 3
                        and v[0] in ("完整支持", "部分支持", "冲突", "未覆盖")
                        and (v[0] == "未覆盖" or str(v[1]) in lines)
                        and isinstance(v[2], str)
                        and v[2].strip()
                        for v in res.values()
                    )
                ):
                    rows.update(res)
                    break
                feedback = "需要本批每个命题编号及对应三列数组，不能使用外层键或不存在的句子编号"
                log("review", feedback)
            else:
                log("review", "整组报告不完整，不采用残缺结果，本批改为逐条补审")
                for fid, claim in batch.items():
                    rows[fid] = one_claim(agent, claim, lines)
        for fid, (decision, num, reason) in rows.items():
            # 检索员漏掉「部位与对象都相同」的较弱命题时，仍需复审该句。
            if decision == "未覆盖" and missing_limits(facts[fid]["命题"], ""):
                for ordinal, sentence in lines.items():
                    if shared_detail(facts[fid]["命题"], sentence):
                        decision, num = "待复核", ordinal
                        break
            if decision == "冲突":
                verdict = agent.ask(
                    "史料冲突复判员",
                    '只检查是否逻辑上无法同时成立。缺少细节不算冲突，计量同义换算后比较。输出 {"status":"冲突/完整支持/部分支持/未覆盖","why":"具体原因"}。完整支持须覆盖完整命题。',
                    {"命题": facts[fid]["命题"], "另一来源": lines[str(num)]},
                    450,
                )
                if verdict.get("status") in (
                    "完整支持",
                    "部分支持",
                    "未覆盖",
                    "冲突",
                ) and verdict.get("why"):
                    decision, reason = verdict["status"], str(verdict["why"])
            quote = lines[str(num)] if decision != "未覆盖" else ""
            covered = missing = ""
            if quote and quote not in body:
                raise Blocked("交叉引文未能在第二机构原文定位")
            if decision in ("完整支持", "部分支持", "待复核"):
                decision, covered, missing, reason = scope_check(
                    agent, facts[fid]["命题"], quote, decision, reason, meta["name"]
                )
            if (
                decision in ("完整支持", "部分支持")
                and len(normalized(quote)) > 35
                and normalized(quote) in normalized(primary_text)
            ):
                decision, reason = "同文", "该句逐字重合，可能转引，不另计"
                covered = missing = ""
            if discrepancies and re.search(r"(?:\d+|[一二三四五六七八九十百千]+)\s*字",facts[fid]["命题"]):
                decision,reason="冲突","同件资料的铭文字数记载不同，暂不采用该数字"
                quote=next(iter(discrepancies[0]["other"].values()))
                covered=missing=""
            evidence.setdefault(fid, []).append(
                dict(
                    status=decision,
                    reason=reason[:210],
                    covered=covered,
                    missing=missing,
                    source=meta,
                    quote=quote,
                    number=str(num),
                )
            )
    keep = []
    for x in pack["approved"]:
        checks = evidence.get(x["id"], [])
        if any(r["status"] == "冲突" for r in checks):
            pack["held"].append(
                dict(x, reason="机构记载有冲突，暂停采用", checks=checks)
            )
        else:
            keep.append(x)
    pack["approved"] = keep
    for key, label in (("supported", "完整支持"), ("partial", "部分支持")):
        report[key] = [
            x["id"] for x in keep if grade(evidence.get(x["id"], [])) == label
        ]
    note = f"入库复核前，另一机构完整支持 {len(report['supported'])} 条，部分支持 {len(report['partial'])} 条。仅完整支持计入多源，冲突项暂缓。"
    pack["limits"].append(note)
    log("source", note)
