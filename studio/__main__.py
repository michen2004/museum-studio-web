import argparse, sys, threading, webbrowser
from .settings import load


def main():
    p = argparse.ArgumentParser(description="物证 · 个人博物馆影片工坊")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "produce", "plan", "render"])
    p.add_argument("target", nargs="?")
    p.add_argument("--port", type=int, default=8769)
    p.add_argument("--open", action="store_true")
    args = p.parse_args()
    if args.command == "serve":
        import uvicorn

        if args.open:
            threading.Timer(1.7, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}/")).start()
        uvicorn.run("studio.web:app", host="127.0.0.1", port=args.port, access_log=False)
        return
    if not args.target:
        p.error("请提供简报 JSON 文件或渲染任务编号")
    from .jobs import folder_for, create, execute
    from .models import Brief

    folder = folder_for(args.target) if args.command == "render" else create(Brief(**load(args.target)))
    print(folder, flush=True)
    status = execute(folder, args.command)
    print(status["message"])
    if status["state"] not in ("planned", "done"):
        sys.exit(1)


if __name__ == "__main__":
    main()
