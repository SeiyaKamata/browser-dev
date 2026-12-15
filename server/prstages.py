import json
import re
import time
from pathlib import Path

NAMES = ("実装", "ローカル AI レビュー", "PR 作成", "CI", "AI レビュー", "指摘対応", "自分のレビュー", "Ready", "承認", "マージ済み")
KEYS = ("impl", "rabbit", "", "", "", "", "self", "", "", "")
LABEL = {"done": "済", "run": "実行中", "todo": "未", "fail": "要対応", "skip": "不要", "now": "次", "wait": "待ち"}
MERGED = {"ci": {"state": "SUCCESS", "pending": 0, "failed": []}, "unresolved": 0, "decision": "APPROVED", "draft": False, "merged": True, "self_reviewed": True, "ai": {"reviewed": True}, "mergeable": "MERGEABLE"}
PR_URL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")


def actionable(p):
    return p["actionable"] if p.get("actionable") is not None else (p.get("unresolved") or 0)


def compute(p, local=None):
    local = local or {}

    def mark(key, auto):
        v = local.get(key) or "todo"
        if v == "skip":
            return "skip"
        if v == "done" or auto:
            return "done"
        return "run" if v == "doing" else "todo"

    ci = (p or {}).get("ci") or {}
    ci_fail = bool(ci.get("failed")) or ci.get("state") in ("FAILURE", "ERROR") or bool(p and p.get("mergeable") == "CONFLICTING")
    ci_run = (ci.get("pending") or 0) > 0 or ci.get("state") == "PENDING"
    ai = "todo"
    if p:
        ai = "done" if (p.get("ai") or {}).get("reviewed") else "run" if (p.get("ai") or {}).get("sent") else "todo"
    fix = "todo"
    if p:
        fix = "done" if p.get("merged") else "todo" if ai in ("todo", "run") else "fail" if p.get("draft") and actionable(p) > 0 else "done"
    approval = "todo"
    if p and p.get("merged"):
        approval = "done"
    elif p and not p.get("draft"):
        approval = "done" if p.get("decision") == "APPROVED" else "fail" if p.get("decision") == "CHANGES_REQUESTED" or actionable(p) > 0 else "wait"
    states = [
        mark("impl", bool(p)),
        mark("rabbit", bool(p and p.get("merged"))),
        "done" if p else "todo",
        "todo" if not p else "fail" if ci_fail else "run" if ci_run else "done" if ci.get("state") == "SUCCESS" else "todo",
        ai,
        fix,
        mark("self", bool(p and p.get("self_reviewed"))),
        "todo" if not p else "todo" if p.get("draft") else "done",
        approval,
        "done" if p and p.get("merged") else "todo",
    ]
    start = 2 if p else 0
    first = next((i for i, x in enumerate(states) if i >= start and x in ("todo", "run")), -1)
    return [{"name": NAMES[i], "key": KEYS[i], "state": "now" if x == "todo" and i == first else x} for i, x in enumerate(states)]


def describe(row_pr, closed, local):
    """カード 1 枚分の、Claude が読む行を返す。row_pr は橋の PR 一覧の 1 件か None。"""
    lines = []
    if row_pr is None:
        if closed:
            done = closed.get("state") == "MERGED"
            lines.append("PR の状態: " + ("マージ済み" if done else "閉じた"))
            stages = compute(MERGED, local) if done else None
        else:
            lines.append("PR の状態: 橋がまだ取得できていません。自分が author の open な PR だけ取得できます")
            stages = None
    else:
        ci = row_pr.get("ci") or {}
        ci_text = "CI 失敗 " + "、".join(f["name"] for f in ci.get("failed", [])) if ci.get("failed") else "CI 実行中" if ci.get("pending") else "CI 成功" if ci.get("state") == "SUCCESS" else "CI 不明"
        bits = ["draft" if row_pr.get("draft") else "Ready", ci_text, f"未解決 {row_pr.get('unresolved', 0)}", f"承認 {row_pr.get('decision') or 'なし'}"]
        if row_pr.get("mergeable") == "CONFLICTING":
            bits.append("競合あり")
        lines.append("PR の状態: " + " / ".join(bits))
        stages = compute(row_pr, local)
    if stages:
        lines.append("進捗: " + " > ".join(f"{s['name']} {LABEL.get(s['state'], s['state'])}" for s in stages))
    elif row_pr is None:
        stages = compute(None, local)
        lines.append("進捗: " + " > ".join(f"{s['name']} {LABEL.get(s['state'], s['state'])}" for s in stages[:2]))
    return lines


def load_state(state_dir):
    try:
        return json.loads((Path(state_dir) / "prs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def age_text(fetched):
    try:
        t = time.mktime(time.strptime(fetched[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return "取得時刻が分かりません"
    minutes = max(0, int((time.time() - t) // 60))
    return f"橋の取得は {fetched[:19].replace('T', ' ')}、{minutes} 分前"
