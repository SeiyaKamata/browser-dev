#!/usr/bin/env python3
"""comments.jsonc を、途中の状態を読まれない形で書き換える。

  comments_cli.py reply    <フォルダ> <file> <quote> <本文>        返信を done で足し、同じ場所の open を answered にする
  comments_cli.py notice   <フォルダ> <本文>                        未返信の通知を open で足す。notify が使う
"""
import datetime
import fcntl
import json
import os
import sys


def unused_created(comments):
    """created はコメントを指す ID なので、既にある値は使わない。"""
    used = {c.get("created") for c in comments}
    t = datetime.datetime.now(datetime.timezone.utc)
    while True:
        created = t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
        if created not in used:
            return created
        t += datetime.timedelta(milliseconds=1)


def load(path, key):
    try:
        with open(path, encoding="utf-8") as f:
            body = f.read()
    except FileNotFoundError:
        return {key: []}
    return json.loads(body) if body.strip() else {key: []}


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def main():
    cmd, folder = sys.argv[1], sys.argv[2]
    args = sys.argv[3:]
    lock = open(os.path.join(folder, ".cm.lock"), "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    if cmd == "reply":
        path = os.path.join(folder, "comments.jsonc")
        data = load(path, "comments")
        file, quote, text = args
        for item in data["comments"]:
            if item.get("status") == "open" and item.get("file") == file and item.get("quote") == quote:
                item["status"] = "answered"
        data["comments"].append({"file": file, "quote": quote, "text": text, "status": "done", "created": unused_created(data["comments"])})
        save(path, data)
    elif cmd == "notice":
        path = os.path.join(folder, "comments.jsonc")
        data = load(path, "comments")
        text = args[0].encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        data["comments"].append({"file": "index.html", "quote": "会話", "text": text, "status": "open", "created": unused_created(data["comments"])})
        save(path, data)
    else:
        sys.exit(__doc__)


main()
