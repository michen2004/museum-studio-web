"""本机史料索引。编审资料只读，联网核准资料单独保存。"""

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from urllib.parse import urlsplit

from .settings import ROOT, load

ANGLES = ["历史沿革", "艺术表现", "工艺技术", "民俗文化", "当代价值"]
KINDS = {"本体", "情境", "观察", "对照", "原理"}


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def build(data, pending=None):
    kb = load(data / "library.json")
    entries, sources = kb["cases"], kb["sources"]
    letters = load(data / "letters.json")
    entries["letters"] = letters["case"]
    sources.update(letters["sources"])
    # 发布时随附的联网核准条目只读。后续在本机复核后，同名记录优先。
    catalog = {p.name: p for section in ("seed", "learned") for p in (data / section).glob("*.json")}
    if pending:
        catalog[pending[0].name] = pending[0]
    paths = sorted((data / "knowledge").glob("*.json")) + [catalog[name] for name in sorted(catalog)]
    for path in paths:
        item = pending[1] if pending and path == pending[0] else load(path)
        if not re.fullmatch("[a-z][a-z0-9_]*", path.stem) or path.stem in {*entries, "auto", "custom"}:
            raise ValueError(f"无效或重复主题 {path.stem}")
        if (
            not isinstance(item["aliases"], list)
            or not item["aliases"]
            or any(len(normalize(a)) < 2 for a in item["aliases"])
        ):
            raise ValueError(f"缺少明确别名 {path.name}")
        if sources.keys() & item["sources"].keys():
            raise ValueError(f"来源编号重复 {path.name}")
        sources.update(item["sources"])
        facts = []
        for f in item["facts"]:
            if f["source"] not in item["sources"] or not f.get("excerpt", "").strip():
                raise ValueError(f"来源或原文缺失 {path.name}")
            slot = f.get("field"), f.get("value")
            facts.append(
                [f[k] for k in ("id", "source", "kind", "angle", "claim", "excerpt")]
                + (list(slot) if any(slot) else [])
            )
        entries[path.stem] = dict(
            title=item["title"],
            match="|".join(map(re.escape, item["aliases"])),
            facts=facts,
            limits=item["limits"],
            verbatim=True,
            **(
                {"admission": item["admission"], "aliases": item["aliases"]}
                if path.parent.name in ("seed", "learned")
                else {}
            ),
        )
    for code, src in sources.items():
        u = urlsplit(src["url"])
        if (
            not src["name"]
            or not src["publisher"]
            or (
                code not in {"PIC", "MATH"}
                and (u.scheme != "https" or not u.hostname or u.username or u.password)
            )
        ):
            raise ValueError(f"来源无效 {code}")
    owners = {}
    for key, group in entries.items():
        if not group["facts"] or not group["title"] or not isinstance(group["limits"], list):
            raise ValueError(f"资料不完整 {key}")
        for fid, source, kind, angle, claim, note, *slot in group["facts"]:
            if (
                not re.fullmatch(r"(?![UP]\d+$)[A-Z]+\d+", fid)
                or fid in owners
                or source not in sources
                or kind not in KINDS
                or angle not in ANGLES
                or len(slot) not in (0, 2)
                or not all(isinstance(v, str) and v.strip() for v in (claim, note, *slot))
            ):
                raise ValueError(f"事实卡格式或编号有误 {key}/{fid}")
            owners[fid] = key
    kb["topics"] = load(data / "topics.json")
    for ids, question in kb["topics"]:
        if not question.strip() or len({owners[i] for i in ids.split()}) != 1:
            raise ValueError(f"选题跨对象或没有依据 {ids}")
    kb["version"] = hashlib.sha256(json.dumps(kb, sort_keys=True).encode()).hexdigest()[:12]
    return kb


KB = build(ROOT / "data")


def learned_match(item, text):
    label = normalize(text).strip("《》")
    label = re.sub(r"^(中国国家博物馆|故宫博物院|北京故宫|国博|故宫)(馆藏|藏品|藏|的|:)", r"\1", label)
    # 新入库的简称不做模糊包含匹配，避免将仿制品或同名异馆藏品当成原件。
    return label in {normalize(x) for x in [item["title"], *item["aliases"]]}


def subjects(text):
    return [
        key
        for key, item in KB["cases"].items()
        if (
            learned_match(item, text)
            if "admission" in item
            else re.search(item["match"], normalize(text), re.IGNORECASE)
            or normalize(item["title"]) in normalize(text)
        )
    ]


def conflicts(facts):
    fields = defaultdict(set)
    for f in facts:
        if f["slot"]:
            name, value = f["slot"]
            fields[name].add(value)
    return {name: sorted(v) for name, v in fields.items() if len(v) > 1}


def records(key):
    item = KB["cases"][key]
    for fid, src, kind, angle, claim, note, *slot in item["facts"]:
        row = dict(id=fid, source=src, kind=kind, angle=angle, claim=claim, note=note, slot=slot)
        if item.get("verbatim"):
            row["excerpt"] = note
        yield row


def search(query=""):
    """命中对象时展示整组，包括冲突项。按词检索时也保留冲突对方。"""
    terms = ["中国国家博物馆" if t == "国博" else normalize(t) for t in query.split() if normalize(t)]
    results = []
    for key, item in KB["cases"].items():
        rows = list(records(key))
        disputed = conflicts(rows)
        for r in rows:
            r["ref"] = KB["sources"][r["source"]]
            r["held"] = bool(r["slot"] and r["slot"][0] in disputed)
        index = normalize(
            " ".join(
                [
                    item["title"],
                    *item["limits"],
                    *(
                        " ".join(
                            [
                                r["id"],
                                r["claim"],
                                r["kind"],
                                r["angle"],
                                r["note"],
                                r["ref"]["publisher"],
                                r["ref"]["name"],
                            ]
                        )
                        for r in rows
                    ),
                ]
            )
        )
        if all(t in index or key in subjects(t) for t in terms):
            results.append(
                dict(
                    key=key,
                    title=item["title"],
                    limits=item["limits"],
                    facts=rows,
                    admission=item.get("admission"),
                )
            )
    return dict(
        version=KB["version"],
        subjects=len(KB["cases"]),
        count=sum(len(x["facts"]) for x in KB["cases"].values()),
        groups=results,
    )


def years(text):
    digits = str.maketrans("〇零一二三四五六七八九", "00123456789")
    return set(re.findall(r"(?<!\d)\d{4}(?=年)", text.translate(digits)))


def crosscheck(key, row, base, disputed):
    """独立于模型的硬限制，只检查标注字段和有明确语义的年份。"""
    statement = normalize(row["claim"] + "。" + row.get("quote", ""))
    for field, values in disputed.items():
        if (
            field in statement
            or (field == "主拱净跨" and re.search(r"跨[度径]|净跨|三十七点", statement))
            or any(v in statement for v in values)
        ):
            return f"知识库的{field}记录有分歧，外部摘录不能直接解除暂缓"
    if row["kind"] == "对照":
        return ""
    matches = subjects(statement)
    if matches and key in KB["cases"] and set(matches) != {key}:
        return "出现其他对象，需要核对主语或改为对照"
    for candidate in base:
        if candidate["kind"] not in ("本体", "情境"):
            continue
        if candidate["slot"]:
            field, value = candidate["slot"]
            if field in statement and value not in statement and re.search(r"\d", statement):
                return f"需复核{field}，参考 {candidate['id']}"
        for action in ("出土", "展出"):
            if action not in statement or action not in candidate["claim"]:
                continue
            a, b = years(statement), years(candidate["claim"])
            if a and b and a != b:
                return f"{action}年份与知识库 {candidate['id']} 不一致，待复核"
    return ""


def suggest(approved, direction, question):
    available = {r["id"]: r for r in approved}
    choices = []
    for ids, title in KB["topics"]:
        refs = ids.split()
        if set(refs) <= available.keys():
            fit = sum(available[i]["angle"] == direction["angle"] for i in refs) / len(refs)
            overlap = len(set(question) & set(title))
            choices.append((overlap, fit, dict(question=title, evidence=refs)))
    if not choices:
        for f in approved:
            if f["kind"] in ("本体", "情境"):
                choices.append(
                    (
                        0,
                        int(f["angle"] == direction["angle"]),
                        dict(
                            question="哪些资料能说明“" + f["claim"].rstrip("。") + "”？", evidence=[f["id"]]
                        ),
                    )
                )
    return [c[2] for c in sorted(choices, key=lambda c: c[:2], reverse=True)[:3]]
