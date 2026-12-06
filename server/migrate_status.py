#!/usr/bin/env python3
"""comments.jsonc の古い open を、返信済みなら answered に直す。

  migrate_status.py <作業置き場>            直す件数を表示する。書き換えない
  migrate_status.py <作業置き場> --apply    書き換える。元のファイルは comments.jsonc.bak に残す

古い仕組みの判定をそのまま使う。人のコメントが open で、同じ file と quote の後ろに、
open でない発言が 1 つでもあれば返信済み。そうでなければ未返信のまま残す。
"""
import json
import os
import shutil
import sys

CHAT = ("index.html", "会話")
SELECTION_SINCE = "2026-11-25T04:35:04.000Z"


def migrate(comments):
    changed = 0
    for i, c in enumerate(comments):
        if c.get("status") != "open":
            continue
        thread = (c.get("file"), c.get("quote"))
        legacy = thread != CHAT and str(c.get("created", "")) < SELECTION_SINCE
        later_reply = any((d.get("file"), d.get("quote")) == thread and d.get("status") != "open" for d in comments[i + 1:])
        if legacy or later_reply:
            c["status"] = "answered"
            changed += 1
    return changed


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = sys.argv[1]
    apply = "--apply" in sys.argv[2:]
    total = kept = 0
    for name in sorted(os.listdir(root)) + [""]:
        folder = os.path.join(root, name)
        path = os.path.join(folder, "comments.jsonc")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                body = f.read()
            data = json.loads(body) if body.strip() else {"comments": []}
        except (OSError, ValueError):
            print("読めない:", path)
            continue
        comments = data.get("comments", [])
        changed = migrate(comments)
        left = sum(1 for c in comments if c.get("status") == "open")
        total += changed
        kept += left
        if changed or left:
            print(f"{name or '(作業置き場)'}: answered にする {changed} 件、open のまま {left} 件")
        if apply and changed:
            shutil.copyfile(path, path + ".bak")
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, path)
    print(f"合計: answered にする {total} 件、open のまま {kept} 件" + ("。書き換えた" if apply else "。書き換えていない"))


if __name__ == "__main__":
    main()
