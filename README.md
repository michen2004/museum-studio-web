# 物证 · 博物馆影片工坊

在浏览器里输入文物名和问题，先看有出处的选题，再选择写剧本、看静态分镜或进入制作。支持人物叙事、结构图解、艺术赏析和档案纪实等讲法。目标片长可设为 2 至 5 分钟。

本仓库是本机运行的网页版。页面由 FastAPI 提供，直接双击 HTML 或只部署到 GitHub Pages 无法运行后端。启动后仅监听本机回环地址，未提供公网用户认证。

## 启动

推荐 Windows 10/11、64 位 Python 3.12。以下命令在项目根目录的 PowerShell 执行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start.cmd
```

如果已安装 uv，也可用以下命令。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.\start.cmd
```

打开 [本机控制台](http://127.0.0.1:8769/)。以后可双击 `start.cmd`。若该端口已有本软件运行，启动器会打开现有实例。要单独启动另一个副本，可执行 `.\.venv\Scripts\python.exe -m studio serve --port 8770 --open`。关闭服务前请等任务结束。

### 第一次试用

1. 在「一句话创作」输入「长信宫灯，灯罩怎样调光？两分半」，点「看看推荐」。也可以只写「赵州桥」，在「调整画像与模式」填写兴趣，比较首选题。
2. 在「史料库」搜索器名、出处或事实编号。初始库含 13 个主题、113 条记录，部分记录因证据分歧被暂缓。网页会区分说明、演绎与已核准事实。
3. 在本机配好 DeepSeek 后，点「生成剧本与分镜」。默认到静态预演为止。需要正式制作时，另行勾选继续配音和渲染，或使用创作简报中的制片按钮。详细剧本、证据和审核记录保存在「我的片库」。

**注意费用与隐私。** 浏览已有史料和预览推荐不调用付费接口。新任务的史料检索、剧本、改稿和审核可多次调用 DeepSeek 并产生费用。联网检索可向机构网站发送文物名。提问、画像类别、引用材料、剧本和审核所需的图像或抽帧可能发给云端。仅本机识图时不上传照片，勾选云端辅助识图后，匹配失败时会提交缩略图。请勿输入敏感信息。

## 本机配置

将 [`.env.example`](.env.example) 复制为根目录的 `.env`，只填写需要的项，保存后重启服务。已经设置的系统环境变量优先。**不要提交密钥、模型或任务。** 仓库不含模型权重，也不会自动下载它们。

| 功能 | 需要准备的内容 |
| --- | --- |
| 本机浏览、查库、规则推荐 | 只需主程序依赖。没有 BGE-M3 时，仍按视角、深度和证据重合度等可用特征推荐。 |
| 语义推荐 | 使用本地 BGE-M3 ONNX，通过 `MUSEUM_BGE_DIR` 指向编码器文件夹。 |
| 核验、编剧、分镜、审片 | 在 `.env` 设置 `DEEPSEEK_API_KEY`，按账号可用模型调整 `DEEPSEEK_MODEL`。文字接口失败时才可手动为本任务切换本机 Qwen。证据不足或内容被退回时不能靠换模型通过审核。 |
| 普通配音与合成 | Kokoro 多语言中文语音包、主环境中的 imageio-ffmpeg 和 Windows 字体。 |
| 写实微电影 | 另需 ComfyUI、画面模型、Qwen3-TTS、中文听写、口型和人脸跟踪组件。云端画面审核仍需要有效的 DeepSeek 配置。 |

### BGE-M3

默认目录为 `models/bge-m3/onnx/`，也可直接指向已有模型。目录中应有 `config.json`、`tokenizer.json`、`model.onnx` 和 `model.onnx_data`。当前 [编码器](studio/encoder.py) 使用 CPU、XLM-RoBERTa 配置、1024 维句向量，输入为 `input_ids` 和 `attention_mask`，输出须包含 `sentence_embedding`。只有词向量输出的导出版本不能直接替换。

可选的本地预编码命令如下。只读取核准题库，不需要 API 密钥。成功后重启服务。索引缺失时会实时编码。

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
- 本机识图的参考文件及摘要见 [data/references.json](data/references.json)。仓库不附原始照片或影片。阳陵虎符的验合镜头需另备[中国国家博物馆登记图对应的原件](https://www.chnmuseum.cn/zp/zpml/csp/202008/t20200826_247415.shtml)，放在 `media/yangling/nmc.jpg`。彩陶观察范例的专用构图需要原始登记照 `media/jar/photo.jpg`。缺失或不匹配时会拦截对应镜头，不能用其他图片充当原件。普通文物可在简报中添加自己的照片和机构来源。
- 确认安装时可打开 [健康检查](http://127.0.0.1:8769/api/health)。这里显示配置与文件就绪情况，实际推理还取决于所装模型、节点和硬件。
