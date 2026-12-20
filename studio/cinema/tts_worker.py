"""独立运行，CPU 半精度 Qwen3-TTS 在制作整片期间只加载一次。"""

import sys, os, json
from pathlib import Path

root = Path.cwd()
for key, val in {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_HOME": str(root / "hf"),
    "OMP_NUM_THREADS": "5",
    "MKL_NUM_THREADS": "5",
    "TORCH_HOME": str(root / "torch"),
    "NUMBA_CACHE_DIR": str(root / "numba"),
    "MPLCONFIGDIR": str(root / "mpl"),
    "CUDA_VISIBLE_DEVICES": "-1",
    "TOKENIZERS_PARALLELISM": "false",
    "GRADIO_ANALYTICS_ENABLED": "False",
}.items():
    os.environ[key] = val
import torch, soundfile as sf
from qwen_tts import Qwen3TTSModel

torch.set_num_threads(5)
torch.set_num_interop_threads(1)
torch.set_grad_enabled(False)
model = Qwen3TTSModel.from_pretrained(
    sys.argv[1], device_map="cpu", dtype=torch.bfloat16, attn_implementation="sdpa", local_files_only=True
)
for line in sys.stdin:
    req = json.loads(line)
    try:
        torch.manual_seed(req["seed"])
        with torch.inference_mode():
            arr, sr = model.generate_custom_voice(
                text=req["say"],
                language="Chinese",
                speaker=req["voice"],
                instruct=req["tone"],
                max_new_tokens=req["limit"],
                temperature=req["temperature"],
                top_k=40,
                top_p=0.93,
                subtalker_temperature=0.79,
                do_sample=True,
            )
        sf.write(Path(req["filename"]).name, arr[0], sr)
        print("STUDIO_OK", flush=True)
    except Exception as ex:
        print("STUDIO_FAILED " + type(ex).__name__, flush=True)
