**[▶ 在线体验个性化推荐](https://michen2004.github.io/museum-studio-web/)**　·　**[观看四部成片和逐镜剧本](https://michen2004.github.io/museum-studio-web/films.html)**　·　[赵州桥分镜预演](https://michen2004.github.io/museum-studio-web/#board)　·　[逐镜图册](https://michen2004.github.io/museum-studio-web/atlas.html)　｜　无需安装、下载模型或填写密钥

# 物证 · 博物馆影片工坊

**输入一件文物或一个问题，先看能讲什么、依据在哪里，再把答案排成镜头。**

比如「赵州桥的四个小拱只是装饰吗？」程序会把问题拆成可以查证的部分。讲到过水空间时，它把水位固定，在同一张图上对照填实与开孔两种情况。打开第 13 镜，还能查到这句旁白用的是哪条史料。

**在线试一试。** 打开演示，保留「长信宫灯」，点一下已选的「机械结构」，只留「绘画构图」。首选题会从调光与导烟变成宫女的姿态与装饰。切到「赵州桥」还能从推荐题跳到对应镜头。也可直接打开[第 13 镜「同一条水线」](https://michen2004.github.io/museum-studio-web/#shot-13)。

在线版覆盖 11 个主题、71 道已审题目。BGE-M3 已提前计算 25 种兴趣组合的语义相似度，浏览器根据你的选择、讲解深度和反馈实时排序。偏好只在本页生效。首页的赵州桥示例是无声分镜预演，可按 150 秒时长自动翻页。自由提问、联网查证和生成新影片需要下方的本机版。[查看演示源码](https://github.com/michen2004/museum-studio-web/tree/gh-pages)

**[作品展示](https://michen2004.github.io/museum-studio-web/films.html)** 收录 4 部有声成片。点封面直接播放，点「完整剧本」中的台词或「全部分镜」中的画面可定位到对应镜头。每部作品都附有史料与创作说明、可下载的逐镜脚本和中文字幕。影视情境和人物对白含艺术演绎。

- [《七十七年》](https://michen2004.github.io/museum-studio-web/films.html#years) · 02:45 · 29 镜　从两张旧戏票讲起，追问一件物证为何走进展柜。
- [《再念一遍》](https://michen2004.github.io/museum-studio-web/films.html#letter) · 02:30 · 22 镜　黑夫与惊的木牍家书里，母亲想再听哪一句？
- [《两半虎符》](https://michen2004.github.io/museum-studio-web/films.html#tally) · 02:30 · 21 镜　两半铭文相同，为什么还要验合？
- [《桥上的四处留白》](https://michen2004.github.io/museum-studio-web/films.html#bridge) · 02:30 · 19 镜　对照水位和桥肩开孔，理解敞肩结构。成片版与首页预演的台词和镜长略有不同。

[快速启动](#快速启动) · [离线分镜示例](#离线分镜示例) · [系统架构](#系统架构) · [角色协作](#角色协作) · [推荐算法](#推荐算法) · [生成与审核](#生成与审核) · [模型配置](#模型配置) · [常见问题](#常见问题)

![本机网页创作台。左边为赵州桥的创作简报，右边为《桥上的四处留白》19 镜预演总览](docs/images/studio.png)

网页由 **FastAPI + 原生 HTML、CSS、JavaScript** 提供。Python 负责任务调度和史料校验，按需调用 DeepSeek 与本机模型。支持 2 至 5 分钟的电影叙事、结构图解、艺术赏析、绘本故事和档案纪实。

| 想做什么 | 最少需要什么 | 会发生什么 |
| --- | --- | --- |
| 查史料、点「看看推荐」 | 安装主程序 | 读取本机资料，不创建任务，不调用付费接口 |
| 复现上图 19 镜 | 主程序、Windows 中文字体 | 运行下方离线示例，使用内置脚本，不需要模型权重 |
| 按兴趣语义选题 | 再配 BGE-M3 ONNX | CPU 本机编码，缺失时保留规则推荐 |
| 在网页为新问题写剧本 | 配置 DeepSeek 密钥 | 核验、编剧与审校可能多次计费，一句话入口默认停在静态分镜 |
| 生成有声影片 | 再按片型配好语音、画面和合成组件 | 制作与审核通过后才交付 MP4。写实微电影还需云端画面审核 |

> **注意费用与隐私。** 浏览已有史料和预览推荐不调用付费接口。新任务的史料检索、剧本、改稿和审核可多次调用 DeepSeek 并产生费用。联网检索可向机构网站发送文物名。提问、画像类别、引用材料、剧本和审核所需的图像或抽帧可能发给云端。仅本机识图时不上传照片，勾选云端辅助识图后，匹配失败时会提交缩略图。请勿输入敏感信息。

## 快速启动

推荐 **Windows 10/11、64 位 Python 3.12**。在 PowerShell 运行下面的命令。若从 GitHub 下载了 ZIP，解压后进入含 `start.cmd` 的文件夹，从第三行开始。

```powershell
git clone https://github.com/michen2004/museum-studio-web.git
Set-Location museum-studio-web
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start.cmd
```

<details>
<summary>已安装 uv 的启动方式</summary>

在仓库根目录执行，二选一即可。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.\start.cmd
```

</details>

1. 打开 [本机控制台](http://127.0.0.1:8769/)。在「一句话创作」输入 **长信宫灯**，点「看看推荐」。在「调整画像与模式」填入兴趣，例如「机械结构、绘画构图」，再看一次。
2. 打开「史料库」，搜「长信宫灯」。初始库含 **13 个主题、113 条记录**，其中包括暂缓使用的记录。点开资料可见编号、原句或定位说明和来源。
3. 下次双击 [start.cmd](start.cmd) 即可。端口已有本软件运行时，会打开现有实例。关闭服务前请等任务结束。首次打开「我的片库」为空。想直接看一套逐镜脚本，请先运行下一节的示例。

> 本机版只监听回环地址。直接双击 `web/index.html` 无法启动 Python 服务。线上演示由独立的 `gh-pages` 分支提供，不连接你的本机服务。本机版没有公网用户认证，请勿直接暴露到公网。

## 离线分镜示例

这套《桥上的四处留白》用于检查从简报到网页分镜的完整路径。它使用 [赵州桥简报](examples/bridge.json)、[内置策展脚本](studio/curated.py) 和本地绘图。**无须申请密钥，也不会生成视频。**

保持网页服务运行，在仓库根目录另开一个 PowerShell 窗口。命令会在本机写入一份演示简报，保留原始示例。

```powershell
New-Item -ItemType Directory -Force -Path .runtime | Out-Null
$b = Get-Content .\examples\bridge.json -Raw -Encoding UTF8 | ConvertFrom-Json
$b.provider = 'library'
$b | Add-Member -NotePropertyMembers @{personalize=$true; draft_only=$true; auto_research=$false}
$b | ConvertTo-Json -Depth 6 | Set-Content .\.runtime\bridge-preview.json -Encoding UTF8
.\.venv\Scripts\python.exe -m studio plan .\.runtime\bridge-preview.json
```

终端提示完成后，刷新「我的片库」并打开《桥上的四处留白》。点击 **对照看图 → 13 → 核对本镜依据**。可用左右方向键切镜，按 Esc 返回。这个命令复用已编排的桥梁示例，网页上的「生成剧本与分镜」则会为新任务调用文字模型。

![第 13 镜同一条水线。左边是固定水位的桥肩对照，右边显示旁白、三个动作节拍、机位和依据 B4](docs/images/storyboard.png)

图中 **B4** 对应减轻自重和增加高水位过水通道。两侧的差异用于说明原理，图上没有给出真实泄洪量。19 镜合计 **150 秒、3,600 帧**，静态预演中的发声时间是估算值。

## 系统架构

![系统架构。浏览器通过同源 HTTP 访问 FastAPI，本机推荐与生成队列分路，生成任务按需访问机构、DeepSeek 和本地模型](docs/images/architecture.svg)

| 入口 | 执行路径 | 返回内容 |
| --- | --- | --- |
| `GET /api/health` · `GET /api/knowledge` | [网页服务](studio/web.py) 读取配置状态与[史料索引](studio/knowledge.py) | 依赖状态、主题和可检索的证据 |
| `POST /api/recommend` | [解析简报](studio/oneliner.py) → [本机预览](studio/personal.py) → [排序](studio/recommend.py) | 同步返回建议、特征权重和题目依据。没有唯一馆藏匹配时提示先查证 |
| `POST /api/pitch` · `POST /api/jobs` | 一句话或详细简报经 [Pydantic 校验](studio/models.py)，由 [jobs.py](studio/jobs.py) 加入本地串行队列 | 返回任务编号，网页轮询 `GET /api/jobs/{id}` |
| `GET /files/{id}/{name}` | 服务端按产物白名单读取任务目录 | 查看图册、下载剧本、证据账本与已完成的影片 |

网页提交时会附 `X-Studio: 1`。以下示例只请求本机推荐。请求和响应都按 UTF-8 处理，避免 Windows PowerShell 将中文读成乱码。

```powershell
$body = @{text='长信宫灯'; profile=@{interests='机械结构、绘画构图';level='进阶'}} | ConvertTo-Json -Depth 4
$response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8769/api/recommend' -Method Post `
  -Headers @{'X-Studio'='1'} -ContentType 'application/json; charset=utf-8' `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
$result = [Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()) | ConvertFrom-Json
$result.topics | Select-Object question, evidence, score
```

## 角色协作

这里的 **Agent 是按任务分工的角色**。Python 决定下一步、可用资料和重试次数。[模型适配器](studio/connect.py) 为不同角色传入专门的指令和结构化数据。同一个模型可以承担多个角色。BGE-M3 计算向量，Python 规则校验编号、得分和时间轴。

![Agent 协作图。沿主线完成需求解析、史料核验、推荐、编剧、审核与分镜。右侧标出缺证、退回、重录、补审和交付条件](docs/images/agents.svg)

下表按实际调用阶段合并相近角色。文字工作默认使用 DeepSeek。脚本和审核记录通过任务目录交接，具体文件取决于片型和已完成的步骤。

| 角色与实现 | 接收什么 | 交给下一步什么 |
| --- | --- | --- |
| [需求解析](studio/oneliner.py) · [观众分析](studio/evidence.py) | 一句话、讲解对象、可选画像 | 解析器提取对象、问题和时长。正式任务结合文字模型确定视角与深度 |
| [馆藏检索](studio/discovery.py) · [原文摘录](studio/research.py) | 展签名、来源页或本机条目 | 机构、网址、原句和候选命题。照片比对只提供检索线索 |
| [历史核验](studio/evidence.py) · [跨馆复核](studio/corroborate.py) · [入库复核](studio/research.py) | 同件材料、引文、冲突字段 | 核准与暂缓清单、支持范围、复核理由，写入 `dossier.json` |
| [选题编辑](studio/topic_pool.py) · [推荐](studio/recommend.py) | 核准命题、审过的题面、兴趣与反馈 | 本机算法返回最多三道候选。新资料没有适用题库时可请求模型出题并另行核验 |
| [视觉导演](studio/approach.py) · [叙事统筹](studio/scriptdesk.py) | 原问或入选题、证据、片长 | 风格、观察顺序、必答分问与核心依据，形成 `direction.json` 和适用的 `agenda.json` |
| [编剧](studio/planner.py) · [档案编剧](studio/narrative.py) · [表演导演](studio/cinema/story.py) | 分问、片型、史实边界 | 分幕写台词与动作，或把旁白对应到图版。人物稿交代情绪、目光、停顿和手势 |
| [史实审校](studio/relations.py) · [连续性编辑](studio/continuity.py) · [观众终审](studio/scriptdesk.py) | 原问、逐镜台词、画面及引文 | 逐项核对关系、重复和结尾回应，退回具体镜号或形成终审记录 |
| [分镜调度](studio/shotbook.py) · [实物绑定](studio/binding.py) | 审过的制作计划、图版与声画提示 | 本机绘制图册，编排帧、节拍、证据与提醒，检查关键动作能否看清 |
| [配音与回听](studio/cinema/voice.py) · [摄影与审片](studio/cinema/vision.py) | 角色、台词、时长和已核参考图 | 微电影使用 Qwen3-TTS、中文听写、ComfyUI 和云端审片，记录每次尝试 |
| [合成与质检](studio/cinema/delivery.py) · [普通渲染](studio/render.py) | 已验收的声音、镜头和字幕时码 | FFmpeg 合成，检查时长、画面和音轨。通过后写入 `film.mp4`、`qc.json` |

## 推荐算法

**只写器名时，系统帮你选问题。已经写明问题时，系统保留原问，单独推荐延伸题。** 例如「灯罩怎样调光」不会因观众喜欢历史，就被替换成「长信宫灯何时出土」。

![推荐结果实拍。机械结构与绘画构图两项兴趣下，首选调光和导烟，另有造型与光烟路径两道备选](docs/images/recommendation.png)

### 先决定哪些题能讲

1. 从同一对象的核准事实中排除暂缓和冲突项。每道候选题关联证据编号，并拆成一个或多个必答分问。
2. [题库校验](studio/topic_pool.py) 把题面、编号、来源、命题与引文绑定为签名。只有签名对应的审核通过，且分问引用的编号合起来恰好覆盖整道题，题目才可进入候选池。材料改变后，旧结论不能直接沿用。
3. 用户有原问时，先用问题相似度独立检索，随后按[原题与并列问句规则](studio/question_match.py)调整。检索得到的近似题只用于找线索。延伸题再经过[部位与操作前提检查](studio/claim_limits.py)、明确排除项和去重筛选。
4. 正式创作还要复核可回答范围。自动选题缺证时可尝试下一题。明确指定的问题或手选题缺证时保留缺口，等待补充材料。

图中的例子先暂缓了两道涉及部位或操作、依据仍不足的题，余下 7 题参与排序。核对依据时会看到，**C3** 支持活动灯罩可调节亮度与方向，**C4** 说明灰尘可沿右臂进入体内并沉积。由此不能推断能消除全部烟尘。可查阅 [长信宫灯事实卡](data/knowledge/lamp.json)。

<details>
<summary>打开史料库实拍，查看 C3、C4 的原句和机构出处</summary>

![史料库筛选长信宫灯后的页面，显示事实编号、原文片段、使用视角和来源链接](docs/images/evidence.png)

</details>

### 再计算问题与观众的相关性

当前参数见 [recommend_config.json](data/recommend_config.json)，版本为 `bge-evidence-1.4`。这些是程序配置的初始权重。每次请求会按实际可用信号重新分配。

| 信号 | 默认权重 | [计算方式](studio/recommend.py) |
| --- | ---: | --- |
| S · 兴趣语义 | 0.45 | 比较兴趣文本、视角标签与候选文本的向量相似度 |
| A · 视角匹配 | 0.25 | 按证据在五个视角中的占比加权，计算与观众兴趣的匹配程度 |
| D · 讲解深度 | 0.15 | 入门、进阶、专业分别记 0、1、2。每相差一级扣 0.5 分 |
| Q · 原问相关性 | 0.15 | 将明确提问与候选文本比较，用于延伸题排序。独立的原问检索只使用 Q |

候选文本由题目、去重后的视角和对应事实陈述组成。BGE-M3 提取 1,024 维句向量，归一化后计算点积，再把相似度限制在 0 至 1。某项特征在任一候选中不可用，就对整组移除该项。

```text
初排分 R = Σ(可用权重 × 对应特征值) / Σ(可用权重)
```

**复算第一题。** 只输入「长信宫灯」，兴趣填「机械结构、绘画构图」，深度选「进阶」，启用本机 BGE-M3，清空旧反馈。此时没有明确提问，Q 不参与初排。三个权重除以 0.85 后，网页显示 52.9%、29.4%、17.6%。第一题得分为 `(0.45 × 0.51543 + 0.25 × 1 + 0.15 × 1) / 0.85 ≈ 0.74346`。它表示本轮相对相关性，不能解读成观众喜欢这道题的概率。

### 为什么第二题的初排分比第三题低

系统用最大边际相关性（MMR）依次选出最多三题。第一轮取初排分最高者。此后每一轮都要考虑当前候选和**已选题中最相近的一题**有多少重复。既比较题面意思，也比较证据编号。

```text
证据重合度 J = 两题共用的证据数 / 两题合并去重后的证据数
重复度 P = 0.60 × 题面语义相似度 + 0.40 × J
本轮分 M = 0.75 × R − 0.25 × max(与各已选题的 P)
```

下表是上图同一次输入的本机计算结果，分数四舍五入。第一轮已选 C3、C4。第二轮用 C2 讲人物造型，能给观众另一种看法。

| 最终顺序 | 选题摘要 | 依据 | 初排分 R | 第二轮分 M |
| --- | --- | --- | ---: | ---: |
| 1 | 灯罩与右臂各做什么 | C3、C4 | 0.7435 | 已选 |
| 2 | 跪坐姿态与表面装饰 | C2 | 0.6393 | **0.4121** |
| 3 | 光和烟尘各走哪条路 | C2、C3、C4 | 0.7153 | 0.3790 |

把兴趣改成「绘画构图」并保持其余条件不变，本次实测的首选就换成了 C2，对应讲法也从结构图解转为艺术赏析。模型导出版本、题库和反馈改变时，分数可能不同。

<details>
<summary>展开视角、反馈衰减、双兴趣和无模型回退规则</summary>

- **视角。** 五个标签是历史沿革、艺术表现、工艺技术、民俗文化、当代价值。手选视角、明确兴趣、职业线索依次参与排序。第一、第二、其余已识别视角的偏好值为 1、0.8、0.65，未提及的视角为 0.25。只有一个偏好时，A 由该题最高匹配值的 60% 和按证据占比加权均值的 40% 组成。
- **反馈。** 浏览器最多保留 40 条显式投票。按新到旧每题只取一票，序号 i 从 0 开始，权重为 `2^(-i/8)`，一票跨多个视角时均分。每个视角的偏向为 `加权正负票之差 / (2 + 加权总票量)`，少量投票的影响会向中性收缩。
- **同题与跨题。** 同题的直接反馈系数为 `0.8 × 2^(-i/8)`，其余部分参考视角偏向。跨题只迁移视角。合成值从 −1 到 1 映射为 0 到 1 的 H。有区分度且有其他信号时，初排改为 `0.82 × R + 0.18 × H`。只有 H 可用时完全按 H 初排。见 [feedback.py](studio/feedback.py)。
- **少推荐。** 没有原问、手选题和指定视角时，若首选与被否定题依据高度重合，可在现有三题里换一个依据不重叠、分数接近的首选。允许的初排差距最多 0.05，并随反馈衰减。见 [feedback_order.py](studio/feedback_order.py)。
- **双兴趣。** 自动模式下明确提出两个兴趣且没有投票时，若前三漏掉其中一项，可尝试只替换第三题。要求 BGE-M3 可用、初排和第三轮得分损失都不超过 0.12，且不增加高重合题对。见 [coverage_choice.py](studio/coverage_choice.py)。
- **没有编码器。** 取消 S 与 Q，重复度只用证据重合度 J。没有其他可用信号时按策展顺序取前三。此时仍保留原问，界面不返回基于向量的相似材料。

</details>

## 生成与审核

想自己走一遍流程，可以先用上面的长信宫灯示例。配好 DeepSeek 后，在「一句话创作」里输入 **给学过绘画的观众讲讲，长信宫灯的灯罩怎样改变光的方向？用两分半钟。** 点「生成剧本与分镜」，在「史料核验」看哪些话有依据，在「逐镜脚本」检查每个动作能否回答问题。

### 从出处到镜头

1. **确定是哪件文物。** [检索与摘录](studio/research.py)先查现有材料。遇到新对象，可读取手填机构正文页，或[自动检索](studio/discovery.py)并逐字比对引文。新资料入库需要至少两段不同的匹配引文和独立复核。两段引文可能来自同一机构，跨机构佐证另算。
2. **判断每条证据能支持到哪一步。** [跨馆复核](studio/corroborate.py)区分完整支持、部分支持、未覆盖和冲突。能证实器物外形的材料，未必能证实其用途。暂缓项不作为既定事实。开启严格档案核验时，至少一条事实要得到另一机构完整支持，还需要两种经确认的实物视角。同图裁切、调色或复制品不能凑足视角数。
3. **把问题变成可拍摄的动作。** [导演与编剧](studio/planner.py)按片型分配工作。结构图解可用[程序绘图](studio/art.py)固定变量做对比。档案纪实把原句落实到[可见部位](studio/sight.py)，给结尾留出回答原问的证据。人物故事则写出角色、视线、表情、动作和说话节奏。戏剧化台词不能充当史料原话。
4. **通读全片并修改。** [关系审校](studio/relations.py)核对谁在什么时候做了什么，以及因果关系是否有出处。连贯性检查关注跨镜指代、短引文复用、相邻镜头是否讲了同一件事。最后回到观众原问检查遗漏。可修改的问题携带镜号和原因退回，缺证时要求补证。
5. **固定分镜。** [分镜图册](studio/shotbook.py)把台词、机位、动作节拍和证据放在同一页。[制作前校验](studio/booklock.py)核对分镜与制作计划。[实物绑定](studio/binding.py)约束关键动作。例如讲虎符合验时，要看清两半的相对位置与接合过程，人物反应特写无法完成这一镜的任务。阳陵虎符有[专用处理](studio/cinema/tally.py)，其他文物能否拍出相同精度取决于实物素材与适配情况。

### 镜头时长怎么算

[时间轴函数](studio/planner.py)以 24 帧每秒编排。每镜优先取剧本指定秒数为权重，未指定时按台词字符数估算。对累计帧数取整，避免逐镜四舍五入造成片尾漂移。

```text
估算权重 wᵢ = min(9, max(6, 2 + 0.21 × 本镜台词字符数))
第 i 镜结束边界 = round(24 × 总秒数 × 前 i 镜权重之和 / 全片权重之和)
第 i 镜帧数 = 本镜结束边界 − 上一镜结束边界
```

赵州桥第 13 镜从第 2243 帧开始，到第 2443 帧前结束，共 200 帧，约 8.33 秒。6 至 9 限制的是估算权重，实际镜长随全片比例变化。正式配音还需要校对录音长度。

### 从分镜到有声成片

一句话入口默认只生成图册。这类任务需要重新提交并勾选「本次继续配音、渲染并生成影片」才能拍摄。想先审稿再继续同一任务，可在「创作简报」选择「先写剧本」。只想核对材料可勾选「仅查证史料」。

[常规渲染](studio/render.py)用本机语音、图像处理与 FFmpeg 合成。下表是[写实微电影](studio/cinema/pipeline.py)的额外处理。录音和场景准备可并行，正式拍摄要等对应台词验收。

| 发生了什么 | 系统怎么处理 |
| --- | --- |
| [回听](studio/cinema/voice.py)发现漏字、重复、削波或节奏异常 | Qwen3-TTS 按表演提示录音，结合中文听写和波形检查，每句外层最多尝试 3 次 |
| [云端审片](studio/cinema/vision.py)连接失败 | 同一份素材先尝试送审最多 3 次，仍无结论时留待[自动补审](studio/cinema/final_review.py)，最多 6 轮。核对文件摘要与镜头要求，未获结论不能交付 |
| 人物、实物或关键动作被明确退回 | 根据意见重拍对应镜头。每批普通镜头最多尝试 3 次，带实物参考的非专用图版镜头最多 5 次，专用图版镜头最多 3 次，均含首次。网络补审单独计数 |
| 镜头获准 | [合成与终检](studio/cinema/delivery.py)核对字幕、声音、画面与时长，写出质检记录和影片。达到重试上限仍不合格时任务会停下并保留原因 |

自动核验能帮助追溯原句和发现冲突。公开展映前仍建议按证据账本复核史实、图像授权、实物细节与戏剧化表达。

## 模型配置

将 [`.env.example`](.env.example) 复制为根目录的 `.env`，只填写需要的项，保存后重启服务。已经设置的系统环境变量优先。**不要提交密钥、模型或任务。** 仓库不含模型权重，也不会自动下载它们。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

| 功能 | 需要准备的内容 |
| --- | --- |
| 本机浏览、查库、规则推荐 | 只需主程序依赖。没有 BGE-M3 时，仍按视角、深度和证据重合度等可用特征推荐。 |
| 语义推荐 | 使用本地 BGE-M3 ONNX，通过 `MUSEUM_BGE_DIR` 指向编码器文件夹。 |
| 核验、编剧、分镜、审片 | 在 `.env` 设置 `DEEPSEEK_API_KEY`，按账号可用模型调整 `DEEPSEEK_MODEL`。文字接口失败时才可手动为本任务切换本机 Qwen。证据不足或内容被退回时不能靠换模型通过审核。 |
| 普通配音与合成 | Kokoro 多语言中文语音包、主环境中的 imageio-ffmpeg 和 Windows 字体。 |
| 写实微电影 | 另需 ComfyUI、画面模型、Qwen3-TTS、中文听写、口型和人脸跟踪组件。云端画面审核仍需要有效的 DeepSeek 配置。 |

### BGE-M3

默认目录为 `models/bge-m3/onnx/`，也可直接指向已有模型。目录中应有 `config.json`、`tokenizer.json`、`model.onnx` 和 `model.onnx_data`。当前 [编码器](studio/encoder.py) 使用 CPU、XLM-RoBERTa 配置、1024 维句向量，输入为 `input_ids` 和 `attention_mask`，输出须包含 `sentence_embedding`。只有词向量输出的导出版本不能直接替换。

下面的命令可选，用于提前编码核准题库，无需 API 密钥。成功后重启服务。索引缺失时会实时编码。

```powershell
.\.venv\Scripts\python.exe -m studio.topic_index
```

### 视频与语音模型

`MUSEUM_MODEL_DIR` 默认指向根目录下的 `models`。模型可放在其他磁盘，用 [配置模板](.env.example) 中的路径变量指向它们即可。请按各模型许可自行准备权重。

| 默认位置或设置 | 文件和用途 |
| --- | --- |
| `models/kokoro-multi-lang-v1_1/` | 基础配音需要 `model.onnx`、`voices.bin`、`tokens.txt`、`lexicon-zh.txt`。 |
| `models/QwenTTS/` | 情感对白用 Qwen3-TTS-12Hz-1.7B-CustomVoice，保留配置、权重、词表和 `speech_tokenizer/`。独立解释器默认为 `models/qenv/Scripts/python.exe`，安装 torch、torchaudio、soundfile、qwen-tts。 |
| `models/asr/` | 中文听写用 Sherpa-ONNX Zipformer CTC small zh int8，包含 `model.int8.onnx` 和 `tokens.txt`。也识别 `sherpa-onnx-zipformer-ctc-small-zh-int8*` 目录。 |
| `models/lip.onnx` | Wav2Lip GAN 96 ONNX。人脸跟踪使用独立的 `models/facecheck/Scripts/python.exe`，需要提供 Face Mesh 的 MediaPipe、NumPy 1.x 和 OpenCV。 |
| `COMFY_URL` | 默认 `http://127.0.0.1:8197`。通常先自行启动 ComfyUI。配置 `COMFY_ROOT`、`COMFY_MODELS` 及 `COMFY_AUTO=1` 后才允许尝试启动独立实例。 |

两个独立环境可以按以下方式准备。主环境使用 NumPy 2，跟踪依赖需要分开安装。

```powershell
py -3.12 -m venv models/qenv
.\models\qenv\Scripts\python.exe -m pip install torch==2.10.0 torchaudio==2.10.0 --index-url https://download.pytorch.org/whl/cpu
.\models\qenv\Scripts\python.exe -m pip install qwen-tts==0.1.1 soundfile "huggingface-hub>=0.34,<1"
py -3.12 -m venv models/facecheck
.\models\facecheck\Scripts\python.exe -m pip install mediapipe==0.10.21 "numpy<2" opencv-contrib-python==4.11.0.86
```

ComfyUI 的模型选择和节点连接写在 [studio/comfy.py](studio/comfy.py)。下面的名称应能在相应加载节点中选到。

- 本地文字重试用 `qwen_3_4b.safetensors`，需要 `TextGenerateV2`。定妆与静帧还要 `z_image_turbo_bf16.safetensors` 和 `ae.safetensors`。
- 视频需要 `MiniMaxH3ImageToVideo`、`MiniMaxH3AddGuide` 及音视频读写节点。扩散模型用 `minimax_h3_fl2va_pruned_int8_convrot.safetensors`，加速 LoRA 用 `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors`。
- 编码器用 `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`。视频与音频 VAE 分别是 `minimax_h3_video_vae_int8_convrot.safetensors` 和 `minimax_h3_audio_vae_fp32.safetensors`。
- 分镜与图文剧本用到 `msyh.ttc`、`msyhbd.ttc`、`simsun.ttc`、`simkai.ttf` 和 `consola.ttf`。可用 `MUSEUM_FONTS` 指定字体目录。

### 数据和参考图

- 网页默认留空个人画像。可直接在网页填写，或在本机新建 `.runtime/profile.json` 作为可选默认值，例如 `{"interests":"历史、构图","level":"进阶"}`。关闭「沿用本项目偏好」后不使用该文件或反馈。浏览器只保存最近 40 条显式选题反馈。
- [data/knowledge](data/knowledge) 和 [data/seed](data/seed) 提供随包史料。后续核准资料写入 `data/learned/`，旧版在 `data/history/`。片库、照片与输出默认写入 `runs/`。这些本地数据不随仓库发布，首次启动片库为空。
- 本机识图的参考文件及摘要见 [data/references.json](data/references.json)。主分支的本机安装包不附原始照片或影片。在线作品单独保存在 `gh-pages` 分支。阳陵虎符的验合镜头需另备[中国国家博物馆登记图对应的原件](https://www.chnmuseum.cn/zp/zpml/csp/202008/t20200826_247415.shtml)，放在 `media/yangling/nmc.jpg`。彩陶观察范例的专用构图需要原始登记照 `media/jar/photo.jpg`。缺失或不匹配时会拦截对应镜头，不能用其他图片充当原件。普通文物可在简报中添加自己的照片和机构来源。
- 确认安装时可打开 [健康检查](http://127.0.0.1:8769/api/health)。这里显示配置与文件就绪情况，实际推理还取决于所装模型、节点和硬件。

## 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 主页打不开 | 确认启动窗口仍在运行，访问 [健康检查](http://127.0.0.1:8769/api/health)。端口冲突时可用 `.\.venv\Scripts\python.exe -m studio serve --port 8770` 启动并访问对应端口 |
| 推荐结果与截图不同 | 检查是否启用 BGE-M3、兴趣顺序、讲解深度与历史投票。无向量模型时仍能查库和做规则推荐 |
| 找不到文物或缺少实物角度 | 补全馆名与正式藏品名，提供能直接读到原文的机构页和同件文物不同视角的图版。可先单独运行史料核验 |
| 写到一半停下 | 打开「任务记录」，区分接口故障、缺证和审校退回。只有文字接口失败且任务允许切换时，网页才提供本机 Qwen 重试 |
| 只有图册，没有 MP4 | 检查任务是否仅做分镜，再检查语音、ComfyUI 节点与审片结果。模型文件就绪不代表实际推理已通过 |

### 任务文件在哪里

默认每个任务放在 `runs/<任务编号>/`。下表按用途列举常见产物，具体取决于任务模式与已完成阶段。

| 想查什么 | 先打开这些文件 |
| --- | --- |
| 最初要求、当前状态与调用记录 | `request.json`、`state.json`、`model-usage.json` |
| 选题、来源和审校理由 | `recommendation.json`、`dossier.json`、`sources.md`、`reviews.json` |
| 导演意图与逐镜台词 | `direction.json`、`plan.json`、`script.md`、`shots.md` |
| 分镜预演与动作时码 | `storyboard.html`、`storyboard.jpg`、`shotbook.json`、`shotbook.md` |
| 试听、字幕与交付 | `audition.wav`、`subtitles.srt`、`qc.json`、`film.mp4` |

排查问题时可先分享去除个人信息的错误提示与相关镜号。请保留 `.env`、观众画像、原始照片和任务目录在本机。
