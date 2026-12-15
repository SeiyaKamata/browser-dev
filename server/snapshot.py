import json
import os
import re
import time
from pathlib import Path

import archive
from works import CHAT_THREAD, read_comments

TITLE_RE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"')
STATUS_RE = re.compile(r'"status"\s*:\s*"(\w+)"')


def small_match(path, regex):
    try:
        m = regex.search(Path(path).read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def list_works(manager, work_root):
    items = []
    for folder in manager.folders():
        name = os.path.basename(folder)
        if folder == work_root:
            continue
        title = small_match(os.path.join(folder, "work.jsonc"), TITLE_RE)
        try:
            title = json.loads('"' + title + '"') if title else name
        except ValueError:
            title = name
        work = manager.works.get(folder)
        items.append({
            "name": name,
            "title": title,
            "work_status": small_match(os.path.join(folder, "work.jsonc"), STATUS_RE),
            "contract_status": small_match(os.path.join(folder, "run-contract.jsonc"), STATUS_RE),
            "updated": int(os.path.getmtime(folder)),
            "state": work.state() if work else None,
        })
    items.sort(key=lambda x: x["name"], reverse=True)
    return items


def read_jsonc(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
        text = re.sub(r"(?m)^\s*//.*$", "", text)
        text = re.sub(r",(\s*[}\]])", r"\1", text)
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


TITLE_TAG_RE = re.compile(r"<title>(.*?)</title>", re.S | re.I)


def html_title(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = TITLE_TAG_RE.search(f.read(8192))
    except OSError:
        return ""
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def work_detail(manager, folder):
    name = os.path.basename(folder)
    meta = read_jsonc(os.path.join(folder, "work.jsonc"))
    html = []
    try:
        for e in os.scandir(folder):
            if e.is_file() and e.name.endswith(".html") and e.name != "index.html" and not e.name.startswith("."):
                html.append({"name": e.name, "title": html_title(e.path), "mtime": int(e.stat().st_mtime * 1000)})
    except OSError:
        pass
    html.sort(key=lambda h: h["name"])
    comments = read_jsonc(os.path.join(folder, "comments.jsonc")).get("comments")
    for h in html:
        mine = [c for c in comments if isinstance(c, dict) and c.get("file") == h["name"]] if isinstance(comments, list) else []
        h["comments"] = len(mine)
        h["open"] = sum(1 for c in mine if c.get("status") == "open")
    work = manager.works.get(folder)
    title = meta.get("title") if isinstance(meta.get("title"), str) and meta.get("title") else name
    summary = meta.get("summary") if isinstance(meta.get("summary"), str) else ""
    archived = [{**a, "title": html_title(os.path.join(folder, archive.DIR, a["name"]))} for a in archive.listing(folder)]
    state = work.state() if work else None
    ctx = state["ctx"] if state and state["ctx"] else read_small(os.path.join(folder, ".ctx.json"))
    return {"name": name, "title": title, "summary": summary, "html": html, "archived": archived, "state": state, "ctx": ctx if ctx.get("window") else None}


def read_small(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def last_reply(folder):
    for c in reversed(read_comments(folder)):
        if c.get("status") == "done" and (c.get("file"), c.get("quote")) == CHAT_THREAD:
            return c.get("created") or ""
    return ""


def overview(manager, work_root, light, pending=0, counts=None, watching=None):
    items = []
    hidden = {"assets", "bin", "bridge", "cmdserver", "kit"}
    for entry in sorted(os.scandir(work_root), key=lambda e: e.name):
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in hidden:
            continue
        folder = entry.path
        row = {"name": entry.name}
        work = manager.works.get(folder)
        if work is not None:
            st = work.state()
            row["working"], row["alive"] = st["working"], st["alive"]
            row["permissions"] = st["permissions"]
            row["bg"] = {"agents": st["agents"], "commands": st["commands"]} if st["working"] and (st["agents"] or st["commands"]) else None
            row["ctx"] = st["ctx"] if st["ctx"] and st["ctx"].get("window") else None
        else:
            row["working"], row["alive"], row["bg"] = False, False, None
            ctx = read_small(os.path.join(folder, ".ctx.json"))
            row["ctx"] = ctx if ctx.get("window") else None
        row["last_reply"] = last_reply(folder)
        if not light:
            files, updated = [], 0
            for f in os.scandir(folder):
                if f.is_file() and not f.name.startswith("."):
                    files.append(f.name)
                    try:
                        updated = max(updated, int(f.stat().st_mtime * 1000))
                    except OSError:
                        pass
            row["files"] = sorted(files)
            row["updated"] = updated
            row["texts"] = {}
            for name in ("work.jsonc", "run-contract.jsonc", "requirements.jsonc", "feature.jsonc"):
                if name in files:
                    try:
                        row["texts"][name] = Path(folder, name).read_text(encoding="utf-8")
                    except OSError:
                        pass
        items.append(row)
    return {"items": items, "pending": pending, "counts": counts or {}, "watching": watching or {}, "usage": read_small(Path(work_root, ".usage.json")), "board": read_small(Path(work_root, "board.json"))}
