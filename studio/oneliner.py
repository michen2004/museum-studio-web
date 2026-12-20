"""从单句中提取本次明确要求。这里不改模型、复用、费用和执行模式。"""

import re
from decimal import Decimal

from .knowledge import KB
from .recommend import TRAITS
from .settings import Blocked

_NUM = r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百]+)"
_TIME = re.compile(
    rf"(?<![第\d.负\-])(?:(?P<min>{_NUM})\s*(?:分钟|分(?![镜析享类段配明为之成别量割开])|min(?:utes?)?|m(?![a-z]))"
    rf"(?:\s*(?:(?P<half>半)|(?P<rem>{_NUM})\s*(?:秒钟?|s(?:ec)?|(?=[，,。！？?]|$))))?"
    rf"|(?P<sec>{_NUM})\s*(?:秒钟?|s(?:ec)?)|(?P<clock>\d{{1,2}})[:：](?P<tail>\d{{2}})(?!\d))",
    re.IGNORECASE,
)
_SHOT_TIME = re.compile(
    rf"(?:每(?:个|一|一个)?|各个|单(?:个)?|第{_NUM}个?)镜(?:头)?(?:时长|控制在|保持|约|大约|不超过|最多|为|用|\s)*"
    rf"(?:{_NUM}\s*(?:秒)?\s*[-~–—至到～]\s*)?{_NUM}\s*(?:秒钟?|s(?:ec)?)",
    re.IGNORECASE,
)
_PRIVATE = re.compile(
    r"我叫|我姓|我是|名叫|我今年|我来自|我毕业|我喜欢|我的姓名|我就职|我的公司|我是一名|兴趣是|职业|专业是|就读|大学生|个人信息|喜好|我的(?:兴趣|爱好|背景|名字|专业)|对.{1,12}(?:有了解|很了解|感兴趣)|本人|姓名|微信|地址|邮箱|手机号?|身份证|联系方式|我在.{0,10}(?:大学|工作|就读)|"
    r"毕业生?|本科|研究生|专业学生|工程师|(?:我|今年)?\d{1,3}岁|\d{7,}|@|https?://|住在|我家在|家住|我住|电话|联络方式"
)
_QUESTION = re.compile(
    r"为[什甚]么|为何|怎样|怎么|如何|什么|哪[里些个年位一]|何[时处人年以]|谁|几[个行字件年]|"
    r"多少|是否|能否|是不是|有没[有]|能不能|难道|可不可以|[吗呢][？?]?$"
)
_NO_FILM = r"剧本|脚本|分镜|[只仅先](?:生成|做|出|看|写|要|需)(?:预览|文案|策划|方案)|不(?:要|用|必|许|得)?(?:AI)?(?:拍摄|出片|渲染|生成视频|拍片|制作影片|做视频)"
_NO_FILM += r"|(?:别|禁止|暂缓|暂停|跳过|无需|不想|不要|先不|不允许|不准|不能)(?:[^，。！？,;；]{0,10})(?:视频|成片|影片|短片|出片|渲染|拍摄|电影)"
_NO_FILM += r"|(?:先|暂时|暂且)?(?:别|不要|不用|不准|不许|不必|禁止|暂不|先不|无需)(?:再|开始)?(?:拍|做片|制片|开拍|生成影片|成片|出视频)"
_PRODUCTION = r"电影|动画|语气|纪录片|记录片|档案纪实|结构图解|艺术赏析|绘本|短片|视频|故事片|剧本|分镜|脚本|文案|镜头|出片|影片|成片|配音|一键|时长|片长|推荐|(?:自动|自主|帮我)(?:挑选|选|选择)(?:问题|主题|题)|我感兴趣的问题|选个题|选题|画像|偏好"
_OBJECT = r"(?:青铜器|编钟|玉衣|俑|剑|鼎|罐|瓶|樽|尊|簋|壶|灯|盘|觚|爵|斝|盉|鬲|釜|戈|矛|钺|印|玺|缸|碑|简|青铜神树|神树|盆|甲骨|玉佩|帛书|木牍|虎符|马|碗|杯|镜|炉|塔|桥|图卷|图)"
_UNCLEAR = "请写明一件文物的展签名称，例如《长信宫灯》。"
_STYLE_REF = re.compile(
    r"(?:(?:类似|像|参考|借鉴|仿照|如同|延续|按照|跟|用|按)《(?:七十七年|再念一遍|两半虎符|合符)》"
    r"(?:的)?(?:那样|一样|风格|节奏|感觉)?|《(?:七十七年|再念一遍|两半虎符|合符)》的?(?:风格|节奏|感觉))"
)

# 只保留明确说出的年龄、职业和兴趣词。规则只生成白名单中的短语，避免姓名和地址混入推荐向量。
_AGE = r"(?:\d{1,3}|[零〇一二两三四五六七八九十百]{1,6})\s*岁"
_FIELD = r"(?:计算机(?:科学与技术)?|软件工程|土木工程|建筑(?:学)?|机械|美术|物理|数学|考古|历史|艺术|设计|文博|理工|工科|理科)"
_JOB = (
    rf"(?:{_FIELD}(?:专业的?|系)?(?:本科生?|研究生|大专生?|大学生|硕士|博士|学生|生)?毕业生?|"
    rf"{_FIELD}(?:专业|系)?(?:本科生?|研究生|大学生|硕士|博士|学生|生|教师|老师)|"
    rf"{_FIELD}专业(?:的)?|"
    r"(?:平面|视觉|工业|建筑|产品|室内|服装|交互|游戏)?设计师|(?:软件|建筑|机械|结构|土木|计算机)?工程师|"
    r"程序员|软件开发者|教师|老师|博物馆讲解员|讲解员|学生|小学生|中学生|初中生|高中生|"
    r"大学生|本科生|研究生|建筑师|摄影师|策展人|考古学家|画家|艺术家|文物修复师|导游)"
)
_CHILD = r"(?:孩子|儿童|小孩(?:子)?|小朋友|小学生|宝宝)"
_KIN = rf"(?:{_CHILD}|女儿|儿子|学生们|同学们?|家人|父母|爸妈|老人|长辈|爸爸|妈妈|朋友)"
_GRADE = r"(?:小学|初中|高中)?[一二三四五六七八九1-9]年级(?:的)?"
_PERSON = (
    rf"(?:(?:今年|刚满|刚)?{_AGE}(?:的)?(?:{_GRADE})?(?:{_JOB}|{_KIN}|观众)?|"
    rf"(?:{_GRADE})?(?:{_JOB}|{_KIN})(?:(?:今年|刚满|刚)?{_AGE})?)"
)
_SELF = re.compile(
    rf"(?:^|(?<=[，,。；;、\s]))(?:我(?:是|今年|刚满)?|本人是?|作为|职业是|我的职业是|今年|是)?"
    rf"(?:一名|一位|一个|名|个)?(?:{_AGE}(?:的)?(?:{_JOB})?|{_JOB})(?=$|[，,。；;、\s]|想|希望|请|给|我|喜欢|对)"
)
_TOPIC = (
    "(?:"
    + "|".join(pattern for _, pattern, _ in TRAITS)
    + "|科幻|故事|漫画|电影|动画|画画)"
)
_TERM = rf"(?:古代|中国古代)?{_TOPIC}{{1,3}}"
_LIKES = rf"{_TERM}(?:(?:和|与|、|及){_TERM})*"
_PREFERENCE = re.compile(
    r"(?:我|他|她|本人)?(?:平时|比较|特别|非常|也|更|很|最)?"
    rf"(?:(?P<cue>不太喜欢|不喜欢|不爱|讨厌|不想看|不想听|不想了解|不要讲|别讲|别谈|喜欢|偏爱|喜爱|爱好是?|兴趣是|懂(?:一些|一点)?)(?:看|听|了解|它的)?(?P<likes>{_LIKES})|"
    rf"对(?P<focus>{_LIKES})(?:也|还|很|比较|非常|特别)?(?P<feeling>不感兴趣|没兴趣|感兴趣|有兴趣|了解|有(?:一定|一些|所)?了解))"
    rf"(?=$|[，,。；;、\s]|想|希望|请|给|我|但|却|更|而|不喜欢|喜欢|的{_PERSON})"
)
_VIEWER = re.compile(
    rf"(?:(?:讲给|说给|送给|给|(?<!作)为|面向|适合|让|观众是|受众是|听众是|对象是)"
    rf"(?:我(?:的|家里?)?|家里|自己)?(?:一名|一个|一位)?(?:的)?"
    rf"(?:(?:爱好|喜欢|偏爱|喜爱|对){_LIKES}(?:感兴趣)?的)?{_PERSON}(?:们|听(?!懂)|看(?!懂))?|"
    rf"(?:^|(?<=[，,。；;]))(?:我的?|我家|家里)?{_KIN}(?:(?:今年|刚满|刚)?{_AGE}|上(?:小学|初中|高中)))"
)


def plan_only(text: str) -> bool:
    """仅用于收紧调用端的执行模式，绝不根据一句话提升权限。"""
    return bool(re.search(_NO_FILM, re.sub(r"\s+", "", text), re.IGNORECASE))


def _quantity(s):
    if s[0].isdigit():
        return Decimal(s)
    n = part = 0
    for ch in s.replace("两", "二").replace("〇", "零"):
        if ch in "十百":
            n += (part or 1) * (10 if ch == "十" else 100)
            part = 0
        else:
            part = 10 * part + "零一二三四五六七八九".index(ch)
    return Decimal(n + part)


def _target(text):
    for match in _VIEWER.finditer(text):
        # “黑夫为什么要写信给父母”中的收信人并非本次观众。
        before = re.split("[，,。；;？！?!]", text[: match.start()])[-1]
        if not re.search(
            r"为什么|为何|怎样|怎么|如何|谁|[寄交传递写留呈献发转托赠信]$", before
        ):
            return match


def for_other_viewer(text: str) -> bool:
    """若委托人明确要求给别人讲，不把委托人画像合并到观众画像。"""
    return _target(text) is not None


def _viewer_info(text):
    """明确指定观众时，丢弃委托人自己的身份和喜好。"""
    target = _target(text)
    info = {}
    for person in [target] if target else _SELF.finditer(text):
        desc = person[0]
        age = re.search(_AGE, desc)
        if age:
            years = int(_quantity(age[0].rstrip(" 岁")))
            if not 1 <= years <= 120:
                raise Blocked("请提供 1 到 120 岁之间的观众年龄。")
            info["age"] = years
        job = re.search(_JOB, desc)
        if job:
            info["occupation"] = job[0].removesuffix("的")
    interests = []
    for match in _PREFERENCE.finditer(text):
        if target and (
            match.start() < target.start() or match[0].startswith(("我", "本人"))
        ):
            continue
        cue = match["cue"] or match["feeling"]
        negative = cue.startswith(("不", "讨厌", "没", "别"))
        for term in re.split("和|与|、|及", match["likes"] or match["focus"]):
            interests.append(("不喜欢" if negative else "") + term)
    if interests:
        info["interests"] = "、".join(dict.fromkeys(interests))[:210]
    # 先清除身份，再提取文物和问题，避免将孩子/职业当成内容要求。
    if target:
        text = text[: target.start()] + text[target.end() :]
    clean = _PREFERENCE.sub("", _SELF.sub("", text))
    child = bool(target and re.search(_CHILD + r"|小学", target[0]))
    child = child or info.get("age", 120) < 13 or info.get("occupation") == "小学生"
    return info, clean, child


def _duration(match):
    if match["clock"]:
        minutes, seconds = int(match["clock"]), int(match["tail"])
    elif match["sec"]:
        minutes, seconds = 0, _quantity(match["sec"])
    else:
        minutes = _quantity(match["min"])
        seconds = 30 if match["half"] else _quantity(match["rem"] or "0")
    total = 60 * minutes + seconds
    if (minutes and seconds >= 60) or not 120 <= total <= 300 or total != int(total):
        raise Blocked("请写明一个 120 至 300 秒之间的片长，例如 2 分半。")
    return int(total)


_MUSEUM = re.compile(
    r"(故宫博物院|故宫|国博|中国国家博物馆|[\u3400-\u9fff]{1,7}博物[馆院])(?:馆藏|藏品|收藏|所藏|展出|藏)?的?[《「『]?$"
)


def _known(text):
    found = {}
    for key, entry in KB["cases"].items():
        match = re.search(entry["match"], text, re.IGNORECASE)
        if match or entry["title"] in text:
            found[key] = (entry["title"], match.group() if match else entry["title"])
    if len(found) > 1 or re.search(
        _OBJECT
        + r"[》」』]?(?:或者|还是|以及|与|跟|和|或|、)[《「『]?[\u3400-\u9fff]{1,16}?"
        + _OBJECT
        + r"(?=[，。！？?的哪都比有谁]|$)",
        text,
    ):
        raise Blocked("检测到多件文物，请指定唯一主角。")
    if found:
        if len(set(re.findall(r"[《「『](.+?)[》」』]", text))) > 1:
            raise Blocked("请只指定一件文物。")
        key, (title, alias) = next(iter(found.items()))
        if alias == "马家窑" and not re.search("罐|照片", text):
            raise Blocked("马家窑只说明文化或地点，请再写出具体器物名称。")
        if key == "ford":
            if alias == "福特剧院" and not re.search(
                "枪|林肯|德林杰|FOTH", text, re.IGNORECASE
            ):
                raise Blocked(_UNCLEAR)
            if alias == "七十七年" and not re.search(
                "福特剧院|林肯|布斯|德林杰|FOTH", text, re.IGNORECASE
            ):
                raise Blocked(_UNCLEAR)
        entry = KB["cases"][key]
        # 对陌生机构的同名物件不能无声复用本地档案。
        if entry.get("admission"):
            museum = _MUSEUM.search(text.split(alias, 1)[0])
            if museum and not any(
                museum[1].endswith(name.removesuffix(title))
                for name in entry["aliases"]
                if name.endswith(title) and name != title
            ):
                raise Blocked("馆名与本地同名档案不匹配，请核对展签。")
        if key == "jar":
            alias = next(
                (
                    m
                    for m in (
                        "马家窑双耳彩陶罐",
                        "双耳彩陶罐",
                        "马家窑彩陶罐",
                        "马家窑陶罐",
                    )
                    if m in text
                ),
                alias,
            )
        if key == "letters" and "黑夫家书" in text:
            alias = "黑夫家书"
        return title, alias
    return None


def _new(text, agent):
    # 显式书名号可提供未收录的检索词。未经查证的名称只供后续检索。
    titles = re.findall(r"[《「『]([^》」』]{2,38})[》」』]", text)
    if len(set(titles)) > 1:
        raise Blocked("请只指定一件文物。")
    if titles:
        title = titles[0]
    else:
        # 只提取短的名词片段。禁止把整句、个人资料或原始提问发给解析模型。
        head = re.split(r"[，。！？,;；：:、]|\s+", text)
        candidates = []
        for part in head:
            if _PRIVATE.search(part):
                continue
            item = re.split(
                r"介绍(?:一下)?|讲一?讲|讲解|讲|聊聊|看懂|想看看?|想了解|关于|以|围绕|主角是|文物是|看看|帮我看|拍一部|(?:帮我|给我)?(?:写|做|拍|生成)(?:一?[个部段份])?|请问|请|把",
                part,
            )[-1]
            item = re.split(
                r"的|是|如何|为什|怎么|怎样|为何|何时|[？?]|能否|用来|做成|做个", item
            )[0]
            if re.fullmatch(r"[\u3400-\u9fff]{1,30}" + _OBJECT, item) and not re.search(
                _PRODUCTION, item
            ):
                candidates.append(item)
        if len(set(candidates)) != 1:
            raise Blocked(_UNCLEAR)
        title = candidates[0]
    if (
        _PRIVATE.search(title)
        or re.search(
            r"^(?:我|你|他|她|它|其|这|那|某|该|刚才|之前|前面|刚刚|上次|上面|眼前|看|上一|下一|"
            r"(?:青铜器|文物|陶罐|手枪|虎符|藏品|展品|古灯|青铜剑|青铜鼎|古桥|石桥|油灯)$)|[或与、]|"
            r"(?:这|那|一|某)[件把个盏柄只座口尊面套块枚对幅]|博物馆里",
            title,
        )
        or not re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9“”·]{2,38}", title)
    ):
        raise Blocked(_UNCLEAR)
    if not titles and agent is not None and getattr(agent, "current", "") != "library":
        result = agent.ask(
            "展签检索词提取员",
            '确认候选名词是否只含一件文物的名称。不得联想、补字或改写。无法判断则返回空。只输出 {"artifact":"原文名称"}。',
            {"候选名词": title},
            120,
        )
        if not isinstance(result, dict) or result.get("artifact") != title:
            raise Blocked(_UNCLEAR)
    return title, title


_FACTUAL = re.compile(
    r"(?:不(?:要|能|许|用|得|想|想看|希望|需要|允许|可以)?|避免|杜绝|拒绝|别|禁止|无)(?:加|加入|出现|含有|有|讲|编)?(?:任何)?(?:虚构|杜撰|演绎|编造|戏说|剧情|编故事)|"
    r"只(?:有|用|讲|看)实物|只(?:要|讲|说|有|用|讲述)?(?:真实)?(?:史实|事实|历史)|严格(?:依据|遵循)史实|真实历史故事"
)
_NEGATED = re.compile(
    r"(?:不要|不用|别|拒绝|禁止|不需要|不想看|不喜欢|不想要|不做|不拍|不希望|不使用)"
    r"(?:(?!而|但是|但我|改用|改成|想看|换成|只要|只看|希望用)[^，,。；;！？?、]){0,14}"
)


def _choices(text, raw):
    options = {}
    factual = bool(_FACTUAL.search(text))
    avoid_movie = any("电影" in neg for neg in _NEGATED.findall(raw))
    positive = _NEGATED.sub("", text)
    angles = [
        (
            "工艺技术",
            r"工艺技术|结构原理|制作工艺|技术视角|工程视角|铸造工艺|结构图解|偏(?:向)?(?:结构|技术|工艺)",
        ),
        ("艺术表现", r"艺术表现|艺术视角|美术视角|艺术赏析|纹样设计"),
        ("民俗文化", r"民俗文化|民俗视角|礼仪习俗"),
        ("当代价值", r"当代价值|收藏价值|现实意义"),
        ("历史沿革", r"历史沿革|历史视角|历史背景"),
    ]
    levels = [
        ("入门", r"入门|小白|通俗|零基础|给孩子|给小朋友|小学生|浅显|初学"),
        ("进阶", r"进阶|深入浅出"),
        (
            "专业",
            r"专业(?:级|版)?(?=[，,。；;、]|$)|专业的?(?:深度|角度|视角|语言|讲解)|学术|专家级",
        ),
    ]
    for name, choices in (("angle", angles), ("level", levels)):
        for option, pattern in choices:
            if re.search(pattern, positive):
                options[name] = option
                break
    if re.search("结构图解|原理图|示意图|图解", positive):
        options["style"] = "结构图解"
    elif re.search("艺术赏析|美术赏析", positive):
        options["style"] = "艺术赏析"
    elif factual or re.search(
        "纪录片|记录片|档案纪实|纪实(?:片|风格)|档案片", positive
    ):
        options["style"] = "档案纪实"
    elif re.search("绘本|童话", positive):
        options["style"] = "绘本故事"
    elif not avoid_movie and re.search(
        "电影|真人剧情|写实剧情|剧情片|故事片", positive
    ):
        options["style"] = "电影叙事"
    elif avoid_movie or re.search(r"写实(?:风格|纪实)", positive):
        options["style"] = "档案纪实"
    if factual or avoid_movie or plan_only(raw):
        options["cinema"] = False
    elif options.get("style") == "电影叙事" and re.search(
        "微电影|剧情片|故事片|电影叙事", positive
    ):
        options["cinema"] = True
    return options


_INTRO = re.compile(
    r"讲清楚?|讲明白|讲述|想知道|想了解|想看看?|想听听?|关心|介绍(?:一下|下)?|请问|想问(?:问|一下|下)?|讲解|解释(?:一下)?|回答|讲一?讲|看看|看懂|讲一下|讲(?!得|法)|呈现|说说|告诉[他她我]"
)
_SKIP = re.compile(
    _PRODUCTION
    + r"|[不别](?:要|用|虚构)|禁止虚构|不虚构|只讲真实|真实史实|仅限|只讲史实|只[看有用讲]实物|一部|选一个|适合我|讲得|观众|角度$|视角$|"
    r"原理图|示意图|图解|别让|关键动作|特写|不想看|亲子|通俗易懂|自动挑|单镜|全片|每镜|写实风格|画面要|我要上课|"
    r"风格由|纪实风格|专业的?语言|^偏(?:向)?(?:结构|技术|工艺)$|(?:信息|史实|史料)(?:必须|一定要?|要|务必)准确|"
    r"(?:专业|入门|进阶)(?:级|版|难度|一点)?$|秒钟|^(?:约|大约|左右|真实|写实|有情感|通俗)$"
)
# 逐词删除客套语，避免整段长输入由多个重叠短语组成时反复回溯。
_GENERIC = re.compile(
    r"(?:这是)?我(?:今天|之前)?在博物[馆院]里?(?:看到|见到)的?|"
    r"请|讲一讲|讲|写|看|做|拍|聊聊|生成|介绍|帮我|给我|我想|关于|以|用|一个|(?:这件|该)(?:文物|藏品)|它|一下|推荐|了解|"
    r"来|进阶|入门|问题|的话|的|故事|吧|好吗|可以吗|左右|国博|中国国家博物馆|主题是|主角是|文物是|为主角|随意|把|成|为例|我希望|"
    r"想|我要|要|希望|能不能|能|你能|可以|可不可以|吗|一段|大约|听|一份|内容|科普|但是|不过|为主题|个|作品|重现|这个|\s"
)
_PICK = re.compile(
    r"(?:什么|哪[个些类种一]|有没(?:有)?).{0,9}(?:话题|主题|问题|选题|题目|切入点|角度)(?:适合|更适合|好|可以|值得|$)|"
    r"(?:推荐|按画像|选题|适合我|帮我挑|挑一?个|选一?个|推[几一]个).{0,25}(?:问题|话题|主题|题目|切入点|角度|题)(?:好|吗|呢|吧)?$|"
    r"(?:我对|你觉得我).{0,24}哪[个些一].{0,6}感兴趣|(?:问题|题目|主题|角度)你来(?:定|选|挑)"
)


def _question(text, title, alias):
    # 保留内容子句原有的顺序与连接词。只清掉制作、时长、风格要求和个人资料。
    parts = re.split(r"([，,。！？?!；;、\n])", text)
    keep = []
    for i in range(0, len(parts), 2):
        part = parts[i].strip()
        sep = parts[i + 1] if i + 1 < len(parts) else ""
        if not part:
            continue
        if _PICK.search(part) and not re.search(
            r"为何|为什么|怎样|如何|何时|谁|多少", part
        ):
            continue
        if _PRIVATE.search(part):
            tail = re.split(
                r"我想知道|我想了解|我想问|请问|请讲讲|请介绍|请解释|请告诉我|想知道|想了解|讲讲|请讲清",
                part,
            )[-1]
            if _PRIVATE.search(tail):
                if _QUESTION.search(part):
                    raise Blocked("请将个人资料和文物问题分开填写。")
                continue
            part = tail
        explicit = _QUESTION.search(part)
        if (_FACTUAL.search(part) or plan_only(part)) and not explicit:
            continue
        if re.search("推荐|选题|画像", part) and not explicit:
            continue
        if re.fullmatch(
            r"(?:你)?(?:能不能|可不可以|可以|能否|能)?(?:只|先|帮我)?(?:做成|换成|拍成|制作|用|生成|出|做|拍|写)"
            r"(?:(?!如何|怎样|为什么|怎么|什么|为何|谁).){0,12}"
            r"(?:电影|纪录片|图解|脚本|剧本|分镜图?|绘本|短片|视频)(?:讲|来讲|解释|呈现)?吗?",
            part,
        ):
            continue
        part = re.sub(
            r"^请?(?:从|按)(?:工艺技术|艺术表现|历史沿革|民俗文化|当代价值|结构原理)的?(?:角度|视角)(?:来)?讲?",
            "",
            part,
        )
        intro = _INTRO.search(part)
        if intro:
            pre = part[: intro.start()]
            if (
                not pre
                or re.fullmatch(
                    r"(?:请|给[我他她]|帮我|用|以|带我|我|让我|来|想|的|约|最|比较|希望|要|更|特别|能|你能|能不能|可以|可不可以|只|先|系统地?|详细地?)+",
                    pre,
                )
                or (
                    not _QUESTION.search(pre)
                    and re.search(
                        _PRODUCTION + r"|角度|视角|进阶|入门|专业级|专业的?语言|图解",
                        pre,
                    )
                )
            ):
                part = part[intro.end() :].lstrip(" ：:的")
        if _QUESTION.search(part):
            part = re.sub(
                r"^(?:请|给我|帮我|想|我)*(?:生成|拍|制作|做|写)一?[部个段]关于",
                "",
                part,
            )
            part = re.sub(
                r"的(?:写实|剧情|入门|专业|进阶|档案|纪实|结构)?(?:微电影|纪录片|图解|短片|分镜|剧本|脚本)$",
                "",
                part,
            )
        if not _QUESTION.search(part) and _SKIP.search(part):
            continue
        rest = part.replace(title, "").replace(alias, "").strip(" 《》“”「」『』：:的")
        if not _GENERIC.sub("", rest):
            continue
        if _QUESTION.search(part) or rest != part or len(rest) >= 2:
            keep.append((part, sep))
    result = "".join(a + b for a, b in keep).strip(" ，,、；;。")
    if len(result) > 340:
        raise Blocked("文物问题超过 340 字，请缩短后提交。")
    return result


def parse(text: str, agent=None) -> dict:
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        raise Blocked("请用一句话指定一件文物和希望了解的内容。")
    # 旧片仅用于说明风格，未指定实物时不能据片名认领旧片的主角。
    text = _STYLE_REF.sub("电影感", text)
    if re.search(
        r"(?<!模)仿|复制|复刻|复原模型|模型玩具|赝品|同款|疑似|可能是|真伪|山寨", text
    ):
        raise Blocked("不能把仿制品或未经确认的对象当作原件，请核对展签。")
    text = _SHOT_TIME.sub("", text)
    if re.search(rf"{_NUM}\s*(?:[-~–—至到～])\s*{_NUM}\s*(?:秒|分|min|s)", text):
        raise Blocked("请指定唯一的目标片长。")
    times = {_duration(match) for match in _TIME.finditer(text)}
    if len(times) > 1:
        raise Blocked("请指定唯一的目标片长。")
    audience, cleaned, child = _viewer_info(_TIME.sub("", text))
    title, alias = _known(cleaned) or _new(cleaned, agent)
    result = {
        "artifact": title,
        "question": _question(cleaned, title, alias),
        **_choices(cleaned, text),
    }
    if times:
        result["duration"] = times.pop()
    if audience:
        result["audience"] = audience
    if child:
        result.setdefault("level", "入门")
    return result
