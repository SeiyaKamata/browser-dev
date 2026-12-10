#!/usr/bin/env python3
"""gh pr create が成功したら、作った PR の URL を作業ディレクトリの .prs.jsonc に足す PostToolUse hook。

作業ディレクトリは環境変数 CLAUDE_WORK_DIR。無いときは何もしない。
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

PR_CREATE = re.compile(r"\bgh\s+pr\s+create\b")
PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)
SPLIT = re.compile(r"&&|\|\||;|\||\n")
HEADER = "// この作業で作った PR の一覧。PR を作ると hook が足す。hook を通らずに作った PR は、手で足してよい。\n"


def is_create(command):
    command = QUOTED.sub("''", HEREDOC.sub("", command))
    return any(PR_CREATE.search(seg) for seg in SPLIT.split(command))


def output_text(response):
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        return "\n".join(str(response.get(k) or "") for k in ("stdout", "output", "content"))
    return json.dumps(response, ensure_ascii=False)


def read_prs(path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    try:
        return list(json.loads(text).get("prs") or [])
    except ValueError:
        return None


def main():
    work_dir = os.environ.get("CLAUDE_WORK_DIR")
    if not work_dir:
        return
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if event.get("tool_name") != "Bash":
        return
    command = (event.get("tool_input") or {}).get("command") or ""
    if not is_create(command):
        return
    found = PR_URL.search(output_text(event.get("tool_response")))
    if not found:
        return
    org, repo, number = found.groups()
    url = found.group(0)
    path = Path(work_dir) / ".prs.jsonc"
    prs = read_prs(path)
    if prs is None or any(p.get("url") == url for p in prs):
        return
    prs.append({
        "url": url,
        "repo": f"{org}/{repo}",
        "number": int(number),
        "added": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(HEADER + json.dumps({"prs": prs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    try:
        import timeline
        items = timeline.load(work_dir)["items"]
        planned = next((i for i in items if i.get("kind") == "pr" and not i.get("pr")), None)
        if planned is not None and not any(i.get("pr") == url for i in items):
            timeline.apply(work_dir, [{"op": "set", "id": planned["id"], "fields": {"pr": url}}], "ai")
        else:
            timeline.apply(work_dir, [{"op": "add", "kind": "pr", "title": f"{repo} #{number}", "pr": url}], "ai")
    except Exception:
        pass


main()
