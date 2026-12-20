"""分离馆藏、情境、对照和观察。外部输入必须先匹配来源原文，再经独立核验。"""

import hashlib
import os
import re
import ssl
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from .connect import ModelError
from .knowledge import ANGLES, KB, conflicts, crosscheck, records, subjects
from .relations import RULES
from .settings import Blocked

STYLES = ["电影叙事", "结构图解", "艺术赏析", "绘本故事", "档案纪实"]
TRUSTED = (
    "nps.gov",
    "fords.org",
    "gov.cn",
    "museum.chnmuseum.cn",
    "chnmuseum.cn",
    "dpm.org.cn",
    "ciae.com.cn",
    "lxzbwg.cn",
    "shanghaimuseum.net",
    "shenzhenmuseum.com",
    "metmuseum.org",
    "britishmuseum.org",
    "mku.edu.cn",
    "edu.cn",
)


def evidence_page(url):
    p = urlparse(url)
    trusted = TRUSTED + tuple(x.strip() for x in os.getenv("MUSEUM_DOMAINS", "").split(",") if x.strip())
    host = p.hostname or ""
    if (
        p.scheme != "https"
        or p.username
        or p.password
        or p.port not in (443, None)
        or not any(host == x or host.endswith("." + x) for x in trusted)
    ):
        raise Blocked("来源须为许可的博物馆或机构 HTTPS 正文页，不能是本机或短链")
    with httpx.stream(
        "GET", url, follow_redirects=False, timeout=14, verify=ssl.create_default_context(), trust_env=False
    ) as r:
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            raise Blocked("来源页未返回正文，需检查原始链接")
        data = bytearray()
        for part in r.iter_bytes():
            data.extend(part)
            if len(data) > 3500000:
                raise Blocked("来源页过大，请选具体馆藏条目")
    soup = BeautifulSoup(bytes(data), "html.parser")
    for tag in soup(["script", "style", "nav", "aside", "footer", "form", "noscript"]):
        tag.decompose()
    return {
        "url": url,
        "publisher": host,
        "name": (soup.title.get_text(strip=True) if soup.title else host)[:100],
        "sha256": hashlib.sha256(data).hexdigest(),
    }, re.sub(r"\s+", "", soup.get_text(" ", strip=True))


def select_case(b):
    if b.case not in ("auto", "custom"):
        return b.case
    matches = subjects(b.artifact or b.question) if b.case == "auto" or b.artifact else []
    return matches[0] if len(matches) == 1 else "custom"


def retrieve(b, uploaded=False, agent=None):
    key = select_case(b)
    template = KB["cases"].get(
        key,
        {
            "title": b.artifact,
            "facts": [],
            "limits": ["图片特征、用户自述及模型记忆不能独立证明文物身份或历史行为。"],
        },
    )
    if key == "custom" and len(subjects(b.artifact or b.question)) > 1:
        raise Blocked("检索到多个研究对象，请在文物名称中指定一件，其他材料列为对照。")
    if key == "custom" and not b.artifact:
        raise Blocked("请填写展签名称、馆藏编号或清楚的文物描述")
    sources = {}
    facts = []
    held = []
    limits = list(template["limits"])
    # 选择内置案例是指定研究对象，不能用提交的另一张图冒充该对象。
    if key in KB["cases"]:
        for row in records(key):
            src = row["source"]
            if uploaded and src == "PIC":
                continue
            sources[src] = KB["sources"][src]
            facts.append(row)
    archived = list(facts)
    disputed = conflicts(archived)
    if uploaded:
        limits.append("本次上传图像仅供观察，未验证为相应馆藏原件。")
    pages = {}
    given = list(b.sources)
    from .cinema import tally

    pinned = key == "tally" and b.cinema
    for j, url in enumerate(b.pages, 1):
        if pinned and url == tally.PAGE:
            continue
        from .models import Source

        try:
            if not agent or agent.current == "library":
                raise Blocked("自动提取需要文字模型")
            if len(url) > 600:
                raise Blocked("链接过长")
            pages[url] = evidence_page(url)
            meta, body = pages[url]
            # 先取名称附近的语境，避免把整站栏目或导航交给编剧。
            pos = body.find(template["title"][:8])
            start = max(0, pos - 220)
            result = agent.ask(
                "机构原文摘录员",
                "从正文逐字摘录和该件文物、该问题直接相关的证据，最多六条。摘录要连续，不改标点，每条至少八个字。"
                "每条只概括一个可核实的事实。不要把另一件物品的特征赋给本件。正文没有对象就返回空数组。"
                '输出 {"facts":[{"quote":"连续原文","claim":"简短中文命题","kind":"本体/情境/对照"}]}。',
                {"对象": template["title"], "问题": b.question, "正文": body[start : start + 5200]},
                1800,
            )
            initial = len(given)
            for row in result.get("facts", [])[:6]:
                if not isinstance(row, dict):
                    continue
                try:
                    given.append(Source(url=url, quote=row["quote"], claim=row["claim"], kind=row["kind"]))
                except (KeyError, ValueError):
                    continue
            if len(given) == initial:
                raise Blocked("未在页面提取到属于该对象的命题")
        except (ValueError, httpx.HTTPError) as e:
            held.append(
                dict(
                    id="P" + str(j),
                    claim="机构页面原文",
                    source_url=url,
                    reason=str(e) if isinstance(e, Blocked) else "不能读取机构来源",
                )
            )
    for i, src in enumerate(given, 1):
        fid = f"U{i}"
        try:
            if src.url not in pages:
                pages[src.url] = evidence_page(src.url)
            meta, body = pages[src.url]
            excerpt = re.sub(r"\s+", "", src.quote)
            if excerpt not in body:
                raise Blocked("给定摘录未在来源页逐字匹配")
            pos = body.index(excerpt)
            sources[fid] = meta
            facts.append(
                dict(
                    id=fid,
                    source=fid,
                    kind=src.kind,
                    angle="待分类",
                    claim=src.claim,
                    quote=src.quote,
                    note=body[max(0, pos - 76) : pos + len(excerpt) + 70],
                    slot=[],
                )
            )
        except (ValueError, httpx.HTTPError) as e:
            held.append(
                {
                    "id": fid,
                    "claim": src.claim,
                    "reason": str(e) if isinstance(e, Blocked) else "不能读取来源页",
                    "source_url": src.url,
                }
            )
    ok = []
    for f in facts:
        reason = ""
        if f["slot"] and f["slot"][0] in disputed:
            reason = "同一字段出现不一致的记录，暂不采用任何精确值"
        elif f["id"].startswith("U"):
            reason = crosscheck(key, f, archived, disputed)
        if reason:
            held.append(dict(f, reason=reason))
        else:
            ok.append(f)
    if disputed:
        limits.extend(f"{name}的资料有分歧，禁止使用精确值。" for name in disputed)
    lookup = dict(
        version=KB["version"],
        subject=key if archived else None,
        ids=[f["id"] for f in archived],
        disputed=disputed,
    )
    pack = dict(
        case=key,
        title=template["title"],
        sources=sources,
        limits=limits,
        candidates=ok,
        held=held,
        knowledge=lookup,
    )
    if template.get("admission"):
        pack["knowledge"]["admission"] = template["admission"]
    if pinned:
        tally.bind(pack)
    return pack


def verify(pack, agent):
    fs = pack.pop("candidates")
    if not fs:
        pack.update(approved=[], verifier="材料不足")
        return pack
    decisions = {}
    if agent.current != "library":
        result = agent.ask(
            "史料核验员",
            RULES +
            "逐条检查命题。知识库中的卡片附有出处定位、原文片段或推导，请判断范围与主语是否越界。外部陈述要与同一对象的知识库依据逐项交叉核对，不得引用暂缓字段。"
            "外部 U 必须由所附原文明确支持，核对主语、时间、数字、地点。不得以常识补全。互相矛盾的两项都暂缓。"
            "按各自的主语分别判断。对照卡的主语是另一件展品或一种文化，无需证明与本件相同。原理卡只检查独立模型在所给假设下是否成立，"
            "不要因实物不符合理想假设而否决正确公式。照片观察只验证眼前所见。严禁把类比当直接证明。"
            '每项给一个结果，不可丢项。输出 {"checks":[{"id":"原ID","status":"通过/存疑/冲突","reason":"简短具体依据","angle":"历史沿革/艺术表现/工艺技术/民俗文化/当代价值"}]}。',
            {
                "对象": pack["title"],
                "边界": pack["limits"],
                "资料": fs,
                "来源机构": {k: s["publisher"] for k, s in pack.get("sources", {}).items()},
                "库内编号": pack.get("knowledge", {}).get("ids", []),
            },
            max(1900, len(fs) * 145),
        )
        for item in result.get("checks", []):
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                fid = item["id"]
                decisions[fid] = (
                    item
                    if fid not in decisions
                    else {"status": "存疑", "reason": "同一编号收到多份判定，需要复核"}
                )
        if not decisions:
            raise ModelError("史料核验员没有返回判定")
    approved = []
    for f in fs:
        if "quote" in f:
            f["note"] = "原文已逐字匹配，完整页面以抓取时 SHA-256 标识"
        if agent.current == "library" and not f["id"].startswith("U"):
            decision = {"status": "通过", "reason": "采用已整理的内置事实卡，未实时调用模型"}
        elif agent.current == "library":
            decision = {"status": "存疑", "reason": "外部资料需要独立核验，请使用文字模型"}
        else:
            decision = decisions.get(f["id"], {})
        f["reason"] = str(decision.get("reason") or "未获得独立核验结论")[:180]
        if decision.get("status") == "通过":
            if f["angle"] == "待分类":
                f["angle"] = decision.get("angle") if decision.get("angle") in ANGLES else "历史沿革"
            approved.append(f)
        else:
            pack["held"].append(f)
    pack.update(approved=approved, verifier=agent.current)
    return pack


def profile_summary(p):
    # 只向模型发送类别。自由文本可能包含姓名、单位或联系方式。
    bg = p.occupation + " " + p.interests
    tags = [
        name
        for name, pattern in (
            ("计算机与工程", "计算机|编程|开发|算法|工程|软件|机械"),
            ("美术与设计", "美术|色彩|艺术|设计|绘画|构图|图形|摄影"),
            ("历史与考古", "历史|考古|博物馆|文物"),
            ("建筑", "建筑|土木"),
            ("文学与影视", "文学|写作|电影|戏剧|影视"),
            ("数理", "数学|物理|化学"),
        )
        if re.search(pattern, bg)
    ]
    age = "未填" if not p.age else "儿童" if p.age < 13 else "青少年" if p.age < 18 else "成年"
    return {
        "年龄段": age,
        "背景与兴趣类别": tags,
        "深度偏好": p.level,
        "学习阶段": "高等教育" if re.search("大学|本科|研究生|硕士|博士", bg) else "未指定",
    }


def infer(b, pack, agent, hint=""):
    p = b.profile
    q = b.question
    bg = p.occupation + p.interests
    tech = r"计算机|编程|程序|工程|建筑|物理|数学|开发|理工|算法|机械"
    creative = r"美术|绘画|设计|艺术|色彩|构图|纹[饰样]|图案|几何"
    rules = [
        ("工艺技术", r"结构|原理|受力|建造|怎么做|如何制作|制造|工艺|投影|怎么造|力学|拱|泄洪|减重"),
        ("艺术表现", creative),
        ("民俗文化", r"民俗|礼仪|习俗|祭祀|仪式|信仰"),
        ("当代价值", r"为什么.*(展|馆|藏)|保存|展出|收藏|入藏|价值|意义|纪念"),
        ("历史沿革", r"故事|历史|人物|年代|何时|哪年|起源|演变|来历|背景|经历"),
    ]
    hits = [a for a, s in rules if re.search(s, q)]
    pref = [a for a, s in rules if re.search(s, bg)]
    if re.search(tech, bg):
        pref.insert(0, "工艺技术")
    child = bool(p.age and p.age < 13)
    angle = (
        hits
        or pref
        or [{"ford": "历史沿革", "jar": "艺术表现", "bridge": "工艺技术"}.get(pack["case"], "历史沿革")]
    )[0]
    style = (
        "结构图解"
        if angle == "工艺技术"
        else "艺术赏析"
        if angle == "艺术表现"
        else "电影叙事"
        if pack["case"] == "ford" or "故事" in q
        else "档案纪实"
    )
    proposed = {}
    if agent.current != "library":
        proposed = agent.ask(
            "观众与提问分析员",
            "提取观众真正想理解的因果问题和表达偏好。问题定主线，职业与兴趣用于类比和深度，年龄只作辅助。不得创造史实。"
            '如果只是宽泛提问，优先考虑其兴趣。输出 JSON {"intent":"一句具体提问","angle":"五维之一","style":"风格之一","depth":"入门/进阶/专业","analogy":"与背景具体相关的类比切入点","reason":"用观众的话解释取舍","secondary":"次视角"}。',
            {
                "画像": profile_summary(p)
                if agent.current in ("auto", "deepseek")
                else p.model_dump(exclude={"nickname"}),
                "问题": q,
                "对象": pack["title"],
                "可选视角": ANGLES,
                "风格": STYLES,
                "线索": hint[:420],
            },
            520,
        )
    if not hits and proposed.get("angle") in ANGLES:
        angle = proposed["angle"]
    available = {f["angle"] for f in pack.get("approved", []) if f["angle"] in ANGLES}
    if not hits and available and angle not in available:
        angle = next((x for x in pref + ANGLES if x in available), angle)
    if b.angle != "自动":
        angle = b.angle
    if proposed.get("style") in STYLES:
        style = proposed["style"]
    if angle == "工艺技术":
        style = "结构图解"
    elif angle == "艺术表现":
        style = "艺术赏析"
    elif pack["case"] == "ford" and angle in ("当代价值", "历史沿革"):
        style = "电影叙事"
    if child and not re.search("纪录片|写实|电影|图解", q):
        style = "绘本故事"
    if re.search("电影|故事片|写实剧情", q):
        style = "电影叙事"
    if re.search("绘本|童话", q):
        style = "绘本故事"
    if re.search("结构图解|原理图|请用图解", q):
        style = "结构图解"
    if re.search("不要.*(演绎|故事|虚构)|只讲史实|纪录片", q):
        style = "档案纪实"
    if b.style != "自动":
        style = b.style
    depth = (
        p.level
        if p.level != "自动"
        else "入门"
        if child
        else proposed.get("depth", "进阶" if pref else "入门")
    )
    secondary = next(
        (
            v
            for v in pref + hits + [proposed.get("secondary"), "历史沿革", "当代价值"]
            if v in ANGLES and v != angle
        ),
        "当代价值",
    )
    lens = "参数实验" if re.search(tech, bg) else "造型观察" if re.search(creative, bg) else "生活经验"
    return dict(
        angle=angle,
        secondary=secondary,
        style=style,
        lens=lens,
        depth=depth if depth in ["入门", "进阶", "专业"] else "入门",
        intent=q
        or ("" if b.provider in ("auto", "deepseek") else str(proposed.get("intent") or "")[:160])
        or "从" + angle + "了解" + pack["title"],
        analogy={
            "参数实验": "拆分变量，逐个比较前后变化",
            "造型观察": "从轮廓和留白看构图",
            "生活经验": "从身边能观察到的细节切入",
        }[lens],
        reason=("采用用户指定风格。" if b.style != "自动" else "")
        + ("提问优先。" if hits else "结合画像和可用材料。")
        + str(proposed.get("reason", ""))[:180],
        provider=agent.current,
        explicit=b.style != "自动",
        child=child,
    )
