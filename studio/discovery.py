"""只在博物馆、文物主管部门的公开目录检索。搜索结果只用于定位详情页。"""

import hashlib
import re
import ssl
import time
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from .knowledge import normalize
from .settings import Blocked

NMC = "https://www.chnmuseum.cn"
DPM = "https://www.dpm.org.cn"
BJ = "https://wwj.baoji.gov.cn"
NAMES = {NMC: "中国国家博物馆", DPM: "故宫博物院", BJ: "宝鸡市文物局"}
PATHS = {
    BJ: r"/zzzb/wbwy/\d{6}/t\d+_\d+\.html",
    NMC: r"/zp/zpml/[a-z0-9_/]+/t\d+_\d+\.shtml",
    DPM: r"/collection/[a-zA-Z0-9_/]+/\d+\.html",
}
PREFIXES = {
    "宝鸡市文物局": BJ,
    "中国国家博物馆": NMC,
    "国博": NMC,
    "故宫博物院": DPM,
    "北京故宫": DPM,
    "故宫": DPM,
}


def clean(text):
    return re.sub(r'[《》“”‘’「」『』"·、（）()，,：:—-]', "", normalize(text))


def query_name(raw):
    text = re.sub(r"\s+", "", raw)
    sites = [NMC, DPM]
    for name, site in PREFIXES.items():
        if text.startswith(name):
            sites = [site]
            text = re.sub(r"^(?:馆藏|藏品|藏|的|：|:)", "", text[len(name) :])
            break
    text = clean(text)
    if not re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9]{2,38}", text) or re.search(
        r"^\d+$|\d{8}|我想|请介绍|这件|这个|一件|不知道|怎么|为什么|博物馆|博物院|手机号|身份证",
        text,
    ):
        raise Blocked(
            "请在名称栏填写一件文物的正式名称，或在史料与出处里补充机构正文链接。"
        )
    return text, sites


def page(client, url, **kwargs):
    # 只重试公开机构的幂等读取，模型调用不经过这里。
    for attempt in range(3):
        try:
            return _read_page(client, url, **kwargs)
        except (httpx.TransportError, httpx.HTTPStatusError):
            if attempt == 2:
                raise Blocked("机构暂未返回可读取页面") from None
            time.sleep(0.6 * (attempt + 1))


def _read_page(client, url, **kwargs):
    data = bytearray()
    with client.stream("GET", url, follow_redirects=False, **kwargs) as r:
        if r.status_code in (429, 500, 502, 503, 504):
            r.raise_for_status()
        if r.status_code != 200:
            raise Blocked("机构暂未返回可读取页面")
        for part in r.iter_bytes():
            data.extend(part)
            if len(data) > 3500000:
                raise Blocked("机构页面过大")
    return bytes(data)


def official(site, link):
    if site not in PATHS or not isinstance(link, str):
        return False
    parts = urlsplit(link)
    return (
        parts.scheme == "https"
        and parts.netloc == urlsplit(site).netloc
        and not parts.query
        and not parts.fragment
        and bool(re.fullmatch(PATHS[site], parts.path))
        and ".." not in link
    )


def bulletin_title(text):
    text=re.sub(r"^首批禁止出国[（(]境[）)]展览文物[—－-]+", "", text.strip()).strip()
    return re.sub(r"[（(]旧称[^）)]+[）)]$","",text)


@lru_cache(maxsize=1)
def bulletin_index(day):
    # 文物局专题按时间分页。缓存链接与标题，真正的正文始终重新读取。
    base = BJ + "/zzzb/wbwy/"
    rows = {}
    with client() as c:
        first=page(c,base).decode("utf-8")
        pagination=re.search(r"createPage\(\s*(\d+)",first)
        count=min(8,int(pagination[1])) if pagination else 1
        def fetch(i):
            return page(c,base+f"index_{i}.html").decode("utf-8")
        with ThreadPoolExecutor(max_workers=3) as pool:
            pages=[first,*pool.map(fetch,range(1,count))]
        for data in pages:
            soup = BeautifulSoup(data, "html.parser")
            for a in soup.select("a[href]"):
                title = (a.get("title") or a.get_text(strip=True)).strip()
                link = urljoin(base, a["href"])
                if title.startswith("首批禁止出国") and official(BJ, link):
                    rows[link] = bulletin_title(title)
    if not rows:
        raise Blocked("无法读取文物局公开目录")
    return tuple((title, url) for url, title in rows.items())


def listings(client, site, term):
    if site == NMC:
        import json

        rows = json.loads(
            page(
                client,
                NMC + "/AdvancedSearchAll",
                params=dict(
                    siteid=5,
                    SearchScope="DOCTITLE",
                    TimeScope="",
                    SortOrder="-RELEVANCE",
                    PageSize=20,
                    PageNum=1,
                    chnls=73,
                    classification=0,
                    cutsize=80,
                    allWords=term,
                    exactWords="",
                    anyWords="",
                    excludeWords="",
                ),
            )
        )["result"]
        for r in rows:
            yield (
                BeautifulSoup(r["dOCTITLE"], "html.parser").get_text(strip=True),
                r["dOCPUBURL"],
            )
    else:
        landing = str(
            httpx.URL(DPM + "/collections/search.html", params={"names": term})
        )
        page(client, landing)
        html = page(
            client,
            DPM + "/searchs/collectioncover.html",
            params=dict(
                tpl_file="explore_collections_search",
                category_id=268,
                times=0,
                types=0,
                names=term,
                objno="",
                grades="",
                dbg=0,
            ),
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": landing},
        )
        soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
        if (
            not soup.select_one(".datalist")
            and "检索" not in soup.get_text()
            and "暂无" not in soup.get_text()
        ):
            raise Blocked("未识别故宫目录格式")
        for link in soup.select(".datalist a[href]"):
            label = link.select_one(".p")
            if label:
                yield label.get_text(strip=True), urljoin(DPM, link["href"])


def same_title(term, title):
    name = clean(title)
    if term == name:
        return True
    # 常见简称只省略材质，画名只允许省略书画家和装裱形式。
    if len(term) >= 4 and name.replace("青铜", "") == term:
        return True
    return bool(
        len(term) >= 4
        and term.endswith("图")
        and re.fullmatch(
            r"[\u4e00-\u9fff]{0,4}" + re.escape(term) + "[卷轴页册]?", name
        )
    )


def client():
    return httpx.Client(
        timeout=18, verify=ssl.create_default_context(), trust_env=False
    )


def national_rows(c, term):
    """精确查询偶尔返回空目录。缩短检索词只用于找候选，最终仍核对原始全名。"""
    probes = [term]
    if 2<=len(term)<=3 and term[-1:] in "簋尊鼎卣盉盘":
        probes.append("“"+term[:-1]+"”青铜"+term[-1])
    match = re.fullmatch(r"([\u3400-\u9fff]{1,8})(青铜[\u3400-\u9fff]{1,4})", term)
    if match:
        probes.append(f"“{match[1]}”{match[2]}")
    if len(term) >= 4:
        probes.extend([term[: max(2, len(term) // 2)], term[-2:]])
    rows = {}
    success = False
    for i, query in enumerate([*dict.fromkeys(probes), term]):
        if i:
            time.sleep(0.6 * i)
        try:
            found = list(listings(c, NMC, query))
        except (Blocked, httpx.HTTPError, ValueError, KeyError, TypeError):
            continue
        success = True
        rows.update({url: title for title, url in found})
        if any(
            official(NMC, url) and same_title(term, title)
            for url, title in rows.items()
        ):
            break
    if not success:
        raise Blocked("未读到有效目录")
    return [(title, url) for url, title in rows.items()]


def lookup(site, term):
    try:
        if site == BJ:
            rows = bulletin_index(int(time.time() // 86400))
        else:
            with client() as c:
                rows = (
                    national_rows(c, term)
                    if site == NMC
                    else list(listings(c, site, term))
                )
        hits = {
            url: title
            for title, url in rows
            if official(site, url) and len(title) <= 65 and (same_title(term, title)
                or (site==NMC and len(term) in (2,3) and clean(title)==term[:-1]+"青铜"+term[-1]))
        }
        return dict(site=NAMES[site], status="已检索", count=len(rows), matches=hits)
    except (Blocked, httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        return dict(site=NAMES[site], status="未读到有效目录", matches={})


def article(site, title, url):
    if not official(site, url):
        raise Blocked("详情页不属于认可的馆藏目录")
    try:
        with client() as c:
            raw = page(c, url)
    except httpx.HTTPError as exc:
        raise Blocked("馆藏正文连接失败，未采用搜索摘要。") from exc
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    tag = soup.select_one('meta[name="ArticleTitle"]')
    label = (tag.get("content", "") if tag else "").strip()
    if site == BJ:
        label = bulletin_title(label)
    body = soup.select_one(
        {
            NMC: ".clum_txt",
            DPM: "#content_with_keyword",
            BJ: "#zoom .TRS_UEDITOR, #zoom .hdpd22, .mcontent .hdpd22",
        }[site]
    )
    if not body or not label or clean(title) != clean(label):
        raise Blocked("目录和馆藏详情页的名称或正文不能对应，已停止入库。")
    for node in body.select("script, style, form, noscript, iframe, [hidden]"):
        node.decompose()
    text = re.sub(r"\s+", "", body.get_text(" ", strip=True))
    if len(text) < 40 or "�" in text:
        raise Blocked("机构正文不足或编码异常，请补充其他出处。")
    return dict(
        name=label,
        url=url,
        publisher=NAMES[site],
        sha256=hashlib.sha256(raw).hexdigest(),
        fetched=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    ), text


def discover(raw, report, log):
    term, sites = query_name(raw)
    log("source", "检索馆藏目录 · " + term)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda x: lookup(x, term), sites))
    if len(sites) > 1 and not any(r["matches"] for r in results):
        log("source", "馆藏目录未命中，核对宝鸡市文物局专题目录")
        sites.append(BJ)
        results.append(lookup(BJ, term))
    report.update(query=term, catalogs=results)
    hits = {
        link: (site, name)
        for site, res in zip(sites, results)
        for link, name in res["matches"].items()
    }
    if not hits:
        raise Blocked(
            "没有在可读的机构目录中找到可确认的藏品。请核对展签全名，或补充机构正文链接。"
        )
    if len(hits) != 1:
        raise Blocked(
            "多件馆藏名称相近，停止自动归属。请补充具体馆名、完整展签名或馆藏链接。"
        )
    url, (site, name) = next(iter(hits.items()))
    log("source", f"读取{NAMES[site]}《{name}》馆藏正文")
    meta, body = article(site, name, url)
    report.update(source=meta, cross_search=True)
    return meta, body
