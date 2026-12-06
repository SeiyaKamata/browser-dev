import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import works

QUERY = """
query($q: String!) {
  search(query: $q, type: ISSUE, first: 50) {
    nodes {
      ... on PullRequest {
        number title url isDraft headRefName headRefOid updatedAt reviewDecision mergeable
        repository { nameWithOwner }
        comments { totalCount }
        recent: comments(last: 5) { nodes { author { login } createdAt body } }
        reviews(last: 30) { nodes { author { login } commit { oid } } }
        reviewThreads(first: 100) { nodes { isResolved } }
        latestReviews(first: 10) { nodes { state submittedAt author { login } } }
        commits(last: 1) { nodes { commit { statusCheckRollup { state contexts(first: 100) { nodes {
          __typename
          ... on CheckRun { name status conclusion detailsUrl }
          ... on StatusContext { context state targetUrl }
        } } } } } }
      }
    }
  }
}
"""

FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
CI_LABEL = {"SUCCESS": "成功", "FAILURE": "失敗", "ERROR": "失敗", "PENDING": "実行中", "EXPECTED": "実行中", None: "なし"}
DECISION_LABEL = {"APPROVED": "approve された", "CHANGES_REQUESTED": "変更の依頼が付いた", "REVIEW_REQUIRED": "レビュー待ちに戻った", None: "レビューの判定が消えた"}
KEEP_SECONDS = 48 * 3600
EMPTY = {"login": "", "prs": [], "fetched": None, "error": None, "actions": {}}
BOT = "coderabbitai"
AI_COMMAND = "@coderabbitai review"
ACTIONS = ("ai_review", "self_review", "ready", "merge")


def summarize_checks(rollup):
    if not rollup:
        return {"state": None, "failed": [], "pending": 0, "total": 0}
    failed, pending, total = [], 0, 0
    for c in rollup["contexts"]["nodes"]:
        total += 1
        if c["__typename"] == "CheckRun":
            name, url = c["name"], c["detailsUrl"]
            if c["status"] != "COMPLETED":
                pending += 1
            elif c["conclusion"] in FAILED:
                failed.append({"name": name, "url": url})
        else:
            name, url = c["context"], c["targetUrl"]
            if c["state"] in ("PENDING", "EXPECTED"):
                pending += 1
            elif c["state"] in FAILED:
                failed.append({"name": name, "url": url})
    return {"state": rollup["state"], "failed": failed, "pending": pending, "total": total}


def ai_evidence(node, rollup):
    head = node.get("headRefOid") or ""
    on_head = any(
        (r["author"] or {}).get("login", "").lower() == BOT and (r.get("commit") or {}).get("oid") == head
        for r in (node.get("reviews") or {"nodes": []})["nodes"]
    )
    check = ""
    if rollup:
        for c in rollup["contexts"]["nodes"]:
            if c["__typename"] == "CheckRun" and c["name"].lower() == "coderabbit":
                check = c["conclusion"] or c["status"] or ""
    finished = [
        c["createdAt"]
        for c in (node.get("recent") or {"nodes": []})["nodes"]
        if (c["author"] or {}).get("login", "").lower() == BOT and ("Review finished" in c["body"] or "summarize by coderabbit" in c["body"])
    ]
    return {"on_head": on_head, "check": check, "finished": finished}


def summarize(node):
    commits = node["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    reviews = node["latestReviews"]["nodes"]
    return {
        "repo": node["repository"]["nameWithOwner"],
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "draft": node["isDraft"],
        "branch": node["headRefName"],
        "sha": node.get("headRefOid") or "",
        "updated": node["updatedAt"],
        "decision": node["reviewDecision"],
        "mergeable": node["mergeable"],
        "comments": node["comments"]["totalCount"],
        "unresolved": sum(1 for t in node["reviewThreads"]["nodes"] if not t["isResolved"]),
        "reviews": [{"by": r["author"]["login"] if r["author"] else "", "state": r["state"], "at": r["submittedAt"]} for r in reviews],
        "ci": summarize_checks(rollup),
        "_ai": ai_evidence(node, rollup),
    }


def key_of(p):
    return f"{p['repo']}#{p['number']}"


def attach_actions(prs, actions):
    live = set()
    for p in prs:
        key = key_of(p)
        live.add(key)
        mine = actions.get(key, {})
        evidence = p.pop("_ai")
        sent = mine.get("ai_review")
        sent_now = bool(sent and sent.get("sha") == p["sha"])
        done = evidence["on_head"] or evidence["check"] == "SUCCESS" or (sent_now and any(t >= sent["at"] for t in evidence["finished"]))
        p["ai"] = {"reviewed": done, "sent": sent_now, "sent_at": sent["at"] if sent_now else None}
        own = mine.get("self_review")
        p["self_reviewed"] = bool(own and own.get("sha") == p["sha"])
    for key in [k for k in actions if k not in live]:
        del actions[key]


def diff(old, new):
    out = []
    if old["ci"]["state"] != new["ci"]["state"]:
        out.append(f"CI が{CI_LABEL.get(new['ci']['state'], '変わった')}になった")
    if old["decision"] != new["decision"]:
        out.append(f"{DECISION_LABEL.get(new['decision'], '判定が変わった')}")
    if new["comments"] > old["comments"]:
        out.append(f"コメントが {new['comments'] - old['comments']} 件増えた")
    if new["unresolved"] != old["unresolved"]:
        out.append(f"未解決が {old['unresolved']} 件から {new['unresolved']} 件になった")
    if old["draft"] and not new["draft"]:
        out.append("Ready for review になった")
    if old["mergeable"] != "CONFLICTING" and new["mergeable"] == "CONFLICTING":
        out.append("コンフリクトした")
    return out


def attach_changes(prs, previous, now):
    old = {(p["repo"], p["number"]): p for p in previous}
    cutoff = now - KEEP_SECONDS
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now))
    for p in prs:
        before = old.get((p["repo"], p["number"]))
        kept = [c for c in (before or {}).get("changes", []) if c["epoch"] >= cutoff]
        if before is not None:
            kept += [{"at": stamp, "epoch": now, "text": t} for t in diff(before, p)]
        elif previous:
            kept.append({"at": stamp, "epoch": now, "text": "新しく見つかった"})
        p["changes"] = kept


class Watcher:
    """gh で自分が author の open な PR を取り、前回との差分つきでメモリに持つ。履歴は state_file に残す。"""

    def __init__(self, state_file, stopping, interval=60, extra_query="", gh=None):
        self.state_file = Path(state_file)
        self.stopping = stopping
        self.interval = interval
        self.extra_query = extra_query.strip()
        self.gh = gh or shutil.which("gh")
        self.lock = threading.Lock()
        self.data = self._load() or dict(EMPTY)

    def _load(self):
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) and isinstance(data.get("prs"), list) else None
        except (OSError, ValueError):
            return None

    def snapshot(self):
        with self.lock:
            return dict(self.data)

    def _gh(self, *args):
        if not self.gh:
            raise RuntimeError("gh コマンドが見つかりません")
        r = subprocess.run([self.gh, *args], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[:300])
        return r.stdout

    def fetch(self):
        login = self._gh("api", "user", "-q", ".login").strip()
        search = f"is:pr is:open archived:false author:{login} {self.extra_query}".strip()
        out = self._gh("api", "graphql", "-f", "query=" + QUERY, "-f", f"q={search}")
        nodes = [n for n in json.loads(out)["data"]["search"]["nodes"] if n]
        prs = sorted((summarize(n) for n in nodes), key=lambda p: p["updated"], reverse=True)
        return {"login": login, "prs": prs}

    def refresh(self):
        started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        try:
            fetched = self.fetch()
            error = None
        except Exception as e:
            works.log("PR の取得に失敗", e)
            fetched = None
            error = str(e)
        with self.lock:
            if fetched is None:
                self.data.update(error=error, errored=started)
            else:
                actions = json.loads(json.dumps(self.data.get("actions") or {}))
                attach_actions(fetched["prs"], actions)
                attach_changes(fetched["prs"], self.data["prs"], int(time.time()))
                fetched.update(fetched=started, error=None, actions=actions)
                self.data = fetched
            self._save()

    def _save(self):
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.state_file)
        except OSError:
            pass

    def find(self, repo, number):
        with self.lock:
            return next((p for p in self.data["prs"] if p["repo"] == repo and p["number"] == number), None)

    def record(self, pr, name):
        with self.lock:
            mine = self.data.setdefault("actions", {}).setdefault(key_of(pr), {})
            mine[name] = {"sha": pr["sha"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            current = next((p for p in self.data["prs"] if key_of(p) == key_of(pr)), None)
            if current is not None:
                if name == "ai_review":
                    current["ai"] = {"reviewed": current["ai"]["reviewed"], "sent": True, "sent_at": mine[name]["at"]}
                else:
                    current["self_reviewed"] = True
            self._save()

    def merge_flag(self, repo):
        info = json.loads(self._gh("api", f"repos/{repo}"))
        for flag, key in (("--squash", "allow_squash_merge"), ("--merge", "allow_merge_commit"), ("--rebase", "allow_rebase_merge")):
            if info.get(key):
                return flag
        raise RuntimeError("使えるマージ方法がありません")

    def act(self, repo, number, action):
        pr = self.find(repo, number)
        if pr is None:
            return 404, "一覧にない PR です"
        ref = ["-R", repo]
        try:
            if action == "self_review":
                self.record(pr, "self_review")
            elif action == "ai_review":
                if pr["ai"]["sent"]:
                    return 409, "このコミットには送信済みです"
                self._gh("pr", "comment", str(number), *ref, "-b", AI_COMMAND)
                self.record(pr, "ai_review")
            elif action == "ready":
                if not pr["draft"]:
                    return 409, "draft ではありません"
                self._gh("pr", "ready", str(number), *ref)
            elif action == "merge":
                if pr["draft"] or pr["decision"] != "APPROVED" or pr["ci"]["state"] != "SUCCESS" or pr["mergeable"] != "MERGEABLE":
                    return 409, "マージできる状態ではありません"
                self._gh("pr", "merge", str(number), *ref, self.merge_flag(repo))
            else:
                return 400, "不明な操作です"
        except RuntimeError as e:
            return 502, str(e)
        threading.Thread(target=self.refresh, daemon=True).start()
        return 200, ""

    def run(self):
        while not self.stopping.is_set():
            self.refresh()
            self.stopping.wait(self.interval)
