"""一个排队任务。配音在 CPU 串行，每次 GPU 拍摄只读取验收过的对应声音。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from .control import ready, Ledger
from .vision import reference, shoot, anchor_key
from .voice import prepare
from ..comfy import Comfy
from ..settings import Blocked


def produce(folder, plan, pack, log):
    ready()
    from .tally import attest

    attest(plan)
    shots = plan["shots"]
    if not shots or shots[-1]["visual"] != "credit" or any("asset" in s for s in shots):
        raise Blocked("原创影片计划含旧素材或缺少片尾")
    if (
        any(
            s["index"] != i
            or s["start"] != (shots[i - 2]["end"] if i > 1 else 0)
            or s["end"] - s["start"] != s["frames"]
            or s["frames"] <= 0
            for i, s in enumerate(shots, 1)
        )
        or shots[-1]["end"] != plan["duration"] * 24
    ):
        raise Blocked("分镜时间轴不连续")
    review = Ledger(folder, log, len(shots) - 1)
    try:
        cues = _generate(review, plan, log)
    except Exception:
        # 配音工作线程已退出，补审已有文件，不创建新镜头，也不掩盖原始停止原因。
        from .final_review import deferred

        try:
            deferred(review, plan, review_only=True)
        except Exception as exc:
            log("warning", f"中止前补审未完成 · {str(exc)[:180]}")
        raise
    from .delivery import deliver

    return deliver(review, plan, pack, cues)


def _generate(review, plan, log):
    shots = plan["shots"]
    api = Comfy(log)
    ready_line = {s["index"]: Event() for s in shots}
    abort = Event()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="audition") as workers:
        spoken = workers.submit(prepare, review, plan, ready_line, abort)
        try:
            refs = {}
            for s in shots[:-1]:
                if spoken.done():
                    spoken.result()
                key = anchor_key(plan, s)
                if key not in refs:
                    refs[key] = reference(review, api, plan, s)
            for s in shots[:-1]:
                while not ready_line[s["index"]].wait(0.6):
                    if spoken.done():
                        spoken.result()
                shoot(review, api, plan, s, refs[anchor_key(plan, s)])
            return spoken.result()
        finally:
            abort.set()
