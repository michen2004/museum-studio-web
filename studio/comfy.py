"""Local-only adapter. One queue, one owned backend, no global process or queue kills."""

import atexit, hashlib, math, os, subprocess, time, uuid, threading
from urllib.parse import urlparse
from pathlib import Path
import httpx
from .settings import local, COMFY_ROOT, COMFY_MODELS, COMFY_URL, WORK, save

_owned = None
_guard = threading.Lock()


def online():
    try:
        return httpx.get(local(COMFY_URL) + "/system_stats", timeout=2, trust_env=False).is_success
    except (ValueError, httpx.HTTPError):
        return False


def ready(log):
    global _owned
    if online():
        return
    with _guard:
        if online():
            return
        port = urlparse(local(COMFY_URL)).port
        exe = COMFY_ROOT / ".venv/Scripts/python.exe"
        if not exe.exists() or not port or os.getenv("COMFY_AUTO", "0") != "1":
            raise RuntimeError("未连接 ComfyUI，请检查 COMFY_URL 或配置本机启动路径")
        base = WORK / "studio-comfy"
        for folder in ["user", "input", "output"]:
            (base / folder).mkdir(parents=True, exist_ok=True)
        log("comfy", "启动本机离线 ComfyUI，使用动态显存")
        if _owned is None or _owned.poll() is not None:
            with (base / "backend.log").open("ab") as fd:
                _owned = subprocess.Popen(
                    [
                        str(exe),
                        "-u",
                        str(COMFY_ROOT / "main.py"),
                        "--listen",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--offline",
                        "--disable-auto-launch",
                        "--disable-all-custom-nodes",
                        "--base-directory",
                        str(base),
                        "--models-directory",
                        str(COMFY_MODELS),
                        "--preview-method",
                        "none",
                    ],
                    cwd=base,
                    stdout=fd,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    env={k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN"))},
                )
        for _ in range(100):
            if online():
                return
            if _owned.poll() is not None:
                break
            time.sleep(1.5)
        raise RuntimeError("ComfyUI 启动异常，详见 studio-comfy/backend.log")


@atexit.register
def release():
    if _owned and _owned.poll() is None:
        try:
            q = httpx.get(local(COMFY_URL) + "/queue", timeout=3, trust_env=False).json()
            if not q["queue_running"] and not q["queue_pending"]:
                _owned.terminate()
        except Exception:
            pass


def node(name, **kwargs):
    return dict(class_type=name, inputs=kwargs)


def frames(seconds):
    return max(124, math.ceil((round(seconds * 24) - 5) / 17) * 17 + 5)


def h3_graph(still, audio, prompt, seconds, seed, tag, w=672, h=256):
    return {
        "1": node(
            "UNETLoader",
            unet_name="minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            weight_dtype="default",
        ),
        "2": node(
            "LoraLoaderModelOnly",
            model=["1", 0],
            lora_name="minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
            strength_model=1.0,
        ),
        "3": node("VAELoader", vae_name="minimax_h3_video_vae_int8_convrot.safetensors"),
        "4": node("VAELoader", vae_name="minimax_h3_audio_vae_fp32.safetensors"),
        "5": node("CLIPLoader", clip_name="qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", type="minimax"),
        "6": node("LoadImage", image=still),
        "7": node("LoadAudio", audio=audio),
        "8": node(
            "MiniMaxH3ImageToVideo",
            clip=["5", 0],
            vae=["3", 0],
            prompt=prompt,
            width=w,
            height=h,
            length=frames(seconds),
            first_frame=["6", 0],
        ),
        "9": node(
            "MiniMaxH3AddGuide",
            positive=["8", 0],
            latent=["8", 1],
            audio=["7", 0],
            audio_vae=["4", 0],
            frame_idx=0,
        ),
        "10": node("BasicGuider", model=["2", 0], conditioning=["9", 0]),
        "11": node("RandomNoise", noise_seed=seed),
        "12": node("KSamplerSelect", sampler_name="res_multistep"),
        "13": node("BasicScheduler", model=["2", 0], scheduler="simple", steps=5, denoise=1.0),
        "14": node(
            "SamplerCustomAdvanced",
            noise=["11", 0],
            guider=["10", 0],
            sampler=["12", 0],
            sigmas=["13", 0],
            latent_image=["8", 1],
        ),
        "15": node("VAEDecode", samples=["14", 0], vae=["3", 0]),
        "16": node("CreateVideo", images=["15", 0], fps=24.0, audio=["7", 0]),
        "17": node(
            "SaveVideo", video=["16", 0], filename_prefix=tag, format="auto", **{"format.codec": "auto"}
        ),
    }


def zgraph(prompt, seed, tag):
    return {
        "1": node("UNETLoader", unet_name="z_image_turbo_bf16.safetensors", weight_dtype="default"),
        "2": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2"),
        "3": node("VAELoader", vae_name="ae.safetensors"),
        "4": node("ModelSamplingAuraFlow", model=["1", 0], shift=3.0),
        "5": node("TextEncodeZImageOmni", clip=["2", 0], prompt=prompt, auto_resize_images=True),
        "6": node("ConditioningZeroOut", conditioning=["5", 0]),
        "7": node("EmptySD3LatentImage", width=896, height=448, batch_size=1),
        "8": node(
            "KSampler",
            model=["4", 0],
            seed=seed,
            steps=9,
            cfg=1.0,
            sampler_name="res_multistep",
            scheduler="simple",
            positive=["5", 0],
            negative=["6", 0],
            latent_image=["7", 0],
            denoise=1.0,
        ),
        "9": node("VAEDecode", samples=["8", 0], vae=["3", 0]),
        "10": node("SaveImage", images=["9", 0], filename_prefix=tag),
    }


class Comfy:
    def __init__(self, log):
        self.log = log
        ready(log)
        self.base = local(COMFY_URL)

    def execute(self, graph, timeout=2400):
        start = time.monotonic()
        with httpx.Client(base_url=self.base, timeout=40, trust_env=False) as c:
            r = c.post("/prompt", json={"prompt": graph, "client_id": uuid.uuid4().hex})
            if not r.is_success:
                raise RuntimeError("ComfyUI 节点校验失败 " + str(list(r.json().get("node_errors", {}))))
            uid = r.json()["prompt_id"]
            self.log("comfy", "本地任务 " + uid)
            while time.monotonic() - start < timeout:
                d = c.get("/history/" + uid).raise_for_status().json().get(uid)
                if d:
                    if d["status"].get("status_str") == "error":
                        err = next((m[1] for m in d["status"]["messages"] if m[0] == "execution_error"), {})
                        raise RuntimeError(
                            "ComfyUI 执行失败 "
                            + str(err.get("node_type", ""))
                            + " "
                            + str(err.get("exception_type", ""))
                        )
                    return d["outputs"]
                time.sleep(1)
            raise TimeoutError("本机渲染超时，任务号 " + uid)

    def generate_text(self, system, prompt, limit, creative=False):
        data = {
            "1": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2"),
            "2": node(
                "TextGenerateV2",
                clip=["1", 0],
                prompt=system + "\n输入数据\n" + prompt,
                max_length=min(limit, 6400),
                sampling_mode="off",
                thinking=False,
            ),
            "3": node("PreviewAny", source=["2", 0]),
        }
        if creative:
            options = dict(
                temperature=0.64,
                top_k=40,
                top_p=0.90,
                min_p=0.04,
                repetition_penalty=1.07,
                presence_penalty=0.0,
                seed=uuid.uuid4().int % (2**32),
            )
            data["2"]["inputs"]["sampling_mode"] = "on"
            data["2"]["inputs"].update({"sampling_mode." + k: v for k, v in options.items()})
        return self.execute(data, 1200)["3"]["text"][0]

    def upload(self, path):
        data = path.read_bytes()
        name = "studio_" + hashlib.sha256(data).hexdigest()[:24] + path.suffix.lower()
        r = httpx.post(
            self.base + "/upload/image",
            files={"image": (name, data)},
            data={"type": "input"},
            timeout=45,
            trust_env=False,
        ).raise_for_status()
        return r.json()["name"]

    def tofile(self, graph, path):
        save(path.with_suffix(".graph.json"), graph)
        results = self.execute(graph)
        for row in results.values():
            for key in ("images", "videos", "gifs"):
                for item in row.get(key, []):
                    if Path(item["filename"]).suffix.lower() != path.suffix:
                        continue
                    params = {k: item[k] for k in ["filename", "subfolder", "type"] if k in item}
                    r = httpx.get(
                        self.base + "/view", params=params, timeout=120, trust_env=False
                    ).raise_for_status()
                    tmp = path.with_suffix(".partial")
                    tmp.write_bytes(r.content)
                    tmp.replace(path)
                    return path
        raise RuntimeError("没有符合格式的 ComfyUI 产物")

    def still(self, prompt, seed, path):
        return self.tofile(zgraph(prompt, seed, "studio_" + uuid.uuid4().hex[:10]), path)

    def film(self, photo, audio, prompt, seconds, seed, path):
        wf = h3_graph(
            self.upload(photo), self.upload(audio), prompt, seconds, seed, "studio_" + uuid.uuid4().hex[:10]
        )
        return self.tofile(wf, path)
