"""作業の題名、レビュアー、手順書のひな形、新しい作業の作成。"""
import json
import os
import re
import time

from comment_store import folder_lock, write_json_atomic
from runtime import CFG, HUB


NAME_BAD = re.compile(r"[^0-9A-Za-z_\-\u3040-\u30ff\u3400-\u9fff々ー]")


def set_title(folder, title):
    from snapshot import read_jsonc
    path = os.path.join(folder, "work.jsonc")
    title = " ".join(title.split())[:80]
    with folder_lock(folder):
        meta = read_jsonc(path)
        meta["title"] = title
        write_json_atomic(path, meta)
    HUB.publish(kind="meta")
    return title

LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def clean_logins(names, limit=10):
    out = []
    for n in names if isinstance(names, list) else []:
        if isinstance(n, str) and LOGIN_RE.match(n) and n not in out:
            out.append(n)
    return out[:limit]


def read_reviewers(folder):
    from snapshot import read_jsonc
    return clean_logins(read_jsonc(os.path.join(folder, "work.jsonc")).get("reviewers"))


def set_reviewers(folder, names):
    from snapshot import read_jsonc
    path = os.path.join(folder, "work.jsonc")
    names = clean_logins(names)
    with folder_lock(folder):
        meta = read_jsonc(path)
        meta["reviewers"] = names
        write_json_atomic(path, meta)
    HUB.publish(kind="meta")
    return names


def candidate_reviewers(path):
    try:
        with open(path, encoding="utf-8") as f:
            return clean_logins(json.load(f).get("reviewers"), 200)
    except (OSError, ValueError, AttributeError):
        return []

TEMPLATE_KEYS = ("title", "kind", "owner", "group", "body")


def read_template(path):
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f).get("template")
    except (OSError, ValueError, AttributeError):
        return []
    return [{k: v for k, v in item.items() if k in TEMPLATE_KEYS} for item in items[:50] if isinstance(item, dict) and isinstance(item.get("title"), str)] if isinstance(items, list) else []


def create_work(title, repo, template=None):
    title = NAME_BAD.sub("", title.replace(" ", "").replace("\u3000", ""))[:35]
    repo = NAME_BAD.sub("", repo).replace("_", "")[:20] or "misc"
    if not title:
        return None
    stamp = time.strftime("%Y%m%d_%H%M")
    name = f"{stamp}_{repo}_{title}"
    folder = os.path.join(CFG.work_root, name)
    n = 1
    while os.path.exists(folder):
        n += 1
        folder = os.path.join(CFG.work_root, f"{name}-{n}")
    os.makedirs(folder)
    write_json_atomic(os.path.join(folder, "work.jsonc"), {"title": title, "repo": repo, "summary": ""})
    if template:
        import timeline
        try:
            timeline.apply(folder, [{"op": "add", **item} for item in template], "human")
        except timeline.TimelineError:
            pass
    return os.path.basename(folder)
