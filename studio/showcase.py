"""本地精选分镜白名单。只展示仍可核对的静态任务，示例输入不读取原用户请求。"""

from .jobs import folder_for, require_book
from .settings import ROOT, Blocked, load


def published():
    path = ROOT / "data" / "showcase.json"
    if not path.is_file() or path.is_symlink():
        return []
    try:
        cards = load(path)
    except (ValueError, OSError):
        return []
    if not isinstance(cards, list):
        return []
    visible = []
    for item in cards[:4]:
        try:
            key = item["id"]
            folder = folder_for(key)
            if (
                folder.is_symlink()
                or load(folder / "state.json").get("state") != "planned"
                or not load(folder / "request.json").get("draft_only")
            ):
                continue
            require_book(folder)
            book = load(folder / "shotbook.json")
            n = len(book["shots"])
            if (
                type(item["shot"]) is not int
                or not 1 <= item["shot"] <= n
                or n != item["count"]
                or not book.get("answers")
                or not (folder / "storyboard.html").is_file()
                or any(
                    not isinstance(item[k], str) or not 1 <= len(item[k]) <= 40
                    for k in ("object", "genre", "feature")
                )
            ):
                continue
            intro = {
                "人物叙事": "用写实微电影讲",
                "结构图解": "用结构图解讲",
                "艺术赏析": "用艺术赏析讲",
                "档案纪实": "用档案纪实讲",
            }[item["genre"]]
            name = item["object"]
            # 只取公开图册已使用的内容。手填画像、原始提问、反馈与内部审核指令均不复制。
            intent = book["intent"].strip().rstrip("。！？?，,")
            prompt = f"{intro}{name}，{intent}？{book['duration']}秒"
            if not intent or len(prompt) > 340:
                continue
            clean = {
                k: item[k]
                for k in ("id", "shot", "count", "object", "feature", "genre")
            }
            visible.append({**clean, "prompt": prompt})
        except (OSError, ValueError, TypeError, KeyError, IndexError, Blocked):
            continue
    return visible
