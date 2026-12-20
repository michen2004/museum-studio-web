"""本机页面和 HTTP API。只返回白名单内的项目产物。"""

from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .comfy import online
from .identify import identify
from .jobs import FILES, create, decode_photo, folder_for, schedule, summary, valid_id
from .knowledge import search
from .models import Brief, Model, PreferenceVote, Profile
from .settings import DS_MODEL, MODELS, ROOT, RUNS, load, secret


class Input(Model):
    brief: Brief
    mode: Literal["plan", "produce", "research"] = "produce"
    image: str | None = Field(None, max_length=12582912)


app = FastAPI(title="物证 · 本地影片工坊", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def same_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != "http://" + request.headers.get("host", ""):
        return JSONResponse({"detail": "仅限同源访问"}, 403)
    if request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "禁止跨站请求"}, 403)
    if request.method == "POST":
        if request.headers.get("x-studio") != "1":
            return JSONResponse({"detail": "需要 X-Studio 请求头"}, 403)
        if int(request.headers.get("content-length", "0")) > 13000000:
            return JSONResponse({"detail": "文件过大"}, 413)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' blob: data:; media-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    return JSONResponse(
        {
            "detail": "参数无效　"
            + "，".join(".".join(map(str, x["loc"][1:])) + " " + x["msg"] for x in e.errors())[:400]
        },
        422,
    )


@app.exception_handler(ValueError)
async def bad(req, e):
    return JSONResponse({"detail": str(e)[:180]}, 400)


@app.exception_handler(FileNotFoundError)
async def absent(req, e):
    return JSONResponse({"detail": "没有此任务或文件"}, 404)


@app.get("/")
def home():
    return FileResponse(ROOT / "web/index.html")


@app.get("/ui/{file}")
def ui(file: str):
    if file not in ("style.css", "cinema.css", "studio.js", "pitch.css", "pitch.js", "schedule.js", "cover.jpg"):
        raise HTTPException(404)
    return FileResponse(ROOT / "web" / file)


@app.get("/api/health")
def health():
    from .cinema.control import capabilities
    from .encoder import encoder_status

    index = search()
    return dict(
        keys={"deepseek": bool(secret("DEEPSEEK_API_KEY"))},
        model=DS_MODEL,
        encoder=encoder_status(),
        knowledge={k: index[k] for k in ("version", "subjects", "count")},
        cinema=capabilities(),
        comfy=online(),
        voice=(MODELS / "kokoro-multi-lang-v1_1/model.onnx").is_file(),
        lips=(MODELS / "lip.onnx").is_file(),
    )


@app.get("/api/knowledge")
def knowledge(q: str = ""):
    if len(q) > 160:
        raise ValueError("检索词过长")
    return search(q)


class Photo(Model):
    image: str = Field(min_length=1, max_length=12582912)


@app.post("/api/identify")
def preview_picture(photo: Photo):
    return identify(decode_photo(photo.image))


@app.get("/api/examples/{case}")
def example(case: str):
    if case == "lamp":
        return load(ROOT / "data/lamp.json")
    if case not in ("ford", "bridge", "jar", "letters", "tally"):
        raise HTTPException(404)
    return load(ROOT / "examples" / (case + ".json"))


@app.get("/api/storyboards")
def storyboards():
    from .showcase import published
    return published()


@app.get("/api/jobs")
def list_jobs():
    jobs = [
        summary(path)
        for path in RUNS.iterdir()
        if path.is_dir() and valid_id(path.name) and path.resolve().parent == RUNS
    ]
    return sorted([j for j in jobs if j], key=lambda j: j["created"], reverse=True)


class Pitch(Model):
    text: str = Field(min_length=1,max_length=340)
    history_context: bool = True
    votes: list[PreferenceVote] = Field(default_factory=list,max_length=40)
    topic_id: str = Field("",pattern=r"^(?:[a-f0-9]{16})?$")
    mode: Literal["plan","produce"]="plan"
    profile: Profile = Field(default_factory=Profile)


def pitch_brief(payload):
    from .oneliner import plan_only
    return Brief(pitch=payload.text,profile=payload.profile,history_context=payload.history_context,
                 votes=payload.votes if payload.history_context else [],
                 topic_id=payload.topic_id,personalize=True,suggest=True,reuse=False,
                 draft_only=payload.mode=="plan" or plan_only(payload.text))


@app.post("/api/recommend")
def recommend_local(payload: Pitch):
    from .personal import preview
    return preview(pitch_brief(payload))


@app.post("/api/pitch",status_code=202)
def pitch_job(payload: Pitch):
    brief=pitch_brief(payload)
    mode="plan" if brief.draft_only else payload.mode
    return {"id":schedule(create(brief),mode),"mode":mode}


@app.post("/api/jobs", status_code=202)
def submit(payload: Input):
    if payload.brief.provider != "deepseek":
        raise ValueError("网页新任务仅使用 DeepSeek API。")
    if payload.brief.pitch:
        raise ValueError("一句话请使用专用接口")
    return {"id": schedule(create(payload.brief, payload.image), payload.mode)}


@app.get("/api/jobs/{key}")
def get(key: str):
    return summary(folder_for(key), True)


@app.post("/api/jobs/{key}/{action}", status_code=202)
def proceed(key: str, action: Literal["render", "retry", "plan", "research", "qwen"]):
    folder = folder_for(key)
    if action == "retry":
        previous = load(folder / "state.json")
        if load(folder/"request.json").get("draft_only"):
            if (folder/"plan.json").exists():
                raise ValueError("已有分镜稿，请新建预演。")
            return {"id":schedule(folder,"plan")}
        action = "render" if (folder / "plan.json").exists() else "produce"
        if (
            previous.get("mode") in ("research", "plan")
            and previous.get("state") in ("failed", "blocked")
            and action != "render"
        ):
            action = previous["mode"]
    if action in ("research", "plan") and (folder / "plan.json").exists():
        raise ValueError("已产出剧本，请新建项目以改写")
    return {"id": schedule(folder, action)}


@app.get("/files/{key}/{name}")
def artifact(key: str, name: str):
    if name not in FILES:
        raise HTTPException(404)
    parent = folder_for(key)
    f = parent / name
    if not f.is_file() or f.resolve().parent != parent:
        raise HTTPException(404)
    if name=="storyboard.html":
        return FileResponse(f,media_type="text/html; charset=utf-8")
    return FileResponse(
        f,
        filename=name
        if name not in ("poster.jpg", "film.mp4", "audition.wav", "contact.jpg", "script.pdf")
        else None,
    )


@app.get("/takes/{key}/{index}")
def preview_take(key: str, index: int):
    from .jobs import optional

    parent = folder_for(key)
    work = parent / "production"
    review = optional(parent / "reviews.json")
    if not review or index < 0 or index >= len(review["entries"]):
        raise HTTPException(404)
    f = work / review["entries"][index]["file"]
    if (
        not f.is_file()
        or f.suffix not in (".png", ".wav", ".mp4")
        or f.resolve().parent != work
        or work.resolve().parent != parent
    ):
        raise HTTPException(404)
    return FileResponse(f)
