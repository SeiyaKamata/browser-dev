"""作業フォルダの comments.jsonc の読み書き。"""
import contextlib
import fcntl
import json
import os
import re
import threading
import time

from runtime import CFG, CHAT_THREAD, HUB, log, now


SECRETS = re.compile(
    r"(sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)

REPLY_LOCK = threading.Lock()


@contextlib.contextmanager
def folder_lock(folder):
    with open(os.path.join(folder, ".cm.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def load_comments(folder):
    try:
        with open(os.path.join(folder, "comments.jsonc"), encoding="utf-8") as f:
            body = f.read()
    except FileNotFoundError:
        return []
    if not body.strip():
        return []
    data = json.loads(body)
    comments = data.get("comments") if isinstance(data, dict) else None
    if not isinstance(comments, list):
        raise ValueError("comments の配列がありません")
    return comments


def read_comments(folder):
    try:
        return load_comments(folder)
    except (OSError, ValueError):
        return []


def write_comments(folder, comments):
    path = os.path.join(folder, "comments.jsonc")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"comments": comments}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def append_comment(folder, entry):
    with folder_lock(folder):
        try:
            comments = load_comments(folder)
        except ValueError as e:
            # 空とみなして書くと全件が消えるので、読めない中身はよけてから書く
            path = os.path.join(folder, "comments.jsonc")
            kept = f"{path}.broken-{time.time_ns()}"
            os.replace(path, kept)
            log("comments.jsonc が読めないので退避しました", kept, e)
            comments = []
        used = {c.get("created") for c in comments}
        offset = 0
        while now(offset) in used:
            offset += 1
        entry = {**entry, "created": now(offset)}
        comments.append(entry)
        write_comments(folder, comments)
    HUB.publish(kind="comments", name=os.path.basename(folder))
    return entry


def write_json_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def thread_of(c):
    return (c.get("file"), c.get("quote"))


def eligible(c):
    return thread_of(c) == CHAT_THREAD or str(c.get("created", "")) >= CFG.selection_since


def pending_comments(folder):
    return [c for c in read_comments(folder) if c.get("status") == "open" and c.get("text") and eligible(c)]


def set_status(folder, createds, status):
    with folder_lock(folder):
        comments = read_comments(folder)
        changed = False
        for c in comments:
            if c.get("status") == "open" and c.get("created") in createds:
                c["status"] = status
                changed = True
        if changed:
            write_comments(folder, comments)
    if changed:
        HUB.publish(kind="comments", name=os.path.basename(folder))
    return changed


def cancel_queued(folder, created):
    return set_status(folder, {created}, "cancelled")


def reply(folder, text, thread=CHAT_THREAD, to=None):
    text = SECRETS.sub("[伏せ字]", text).strip() or "（返答が空でした）"
    entry = {"file": thread[0], "quote": thread[1], "text": text, "status": "done"}
    if to:
        entry["to"] = to
    with REPLY_LOCK:
        append_comment(folder, entry)
