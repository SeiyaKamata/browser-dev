import fcntl
import json
import os
import re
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
          ... on CheckRun { name status conclusion detailsUrl startedAt completedAt }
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
EMPTY = {"login": "", "prs": [], "fetched": None, "error": None, "actions": {}, "closed": {}}
BOT = "coderabbitai"
AI_COMMAND = "@coderabbitai review"
ACTIONS = ("ai_review", "self_review", "ready", "merge")
PR_URL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
PRS_FILE = ".prs.jsonc"
LOCK = ".prs.lock"
PRS_HEADER = "// この作業の PR の一覧。PR を作ると hook が足す。画面からも足せる。watch が true の PR は、橋が変化を見張る。\n"


def summarize_checks(rollup):
    if not rollup:
        return {"state": None, "failed": [], "pending": 0, "total": 0}
    failed, pending, total = [], 0, 0
    latest = {}
    for i, c in enumerate(rollup["contexts"]["nodes"]):
        key = (c["__typename"], c.get("name") or c.get("context"))
        stamp = (c.get("startedAt") or "", i)
        if key not in latest or stamp >= latest[key][0]:
            latest[key] = (stamp, c)
    for _, c in latest.values():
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
    state = "FAILURE" if failed else "PENDING" if pending else "SUCCESS" if total else rollup["state"]
    return {"state": state, "failed": failed, "pending": pending, "total": total}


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


def lkey(repo, number):
    return f"{repo.lower()}#{number}"


def row_key(row):
    repo, number = row.get("repo"), row.get("number")
    found = PR_URL.search(str(row.get("url") or ""))
    if found and not (repo and number):
        repo, number = found.group(1), int(found.group(2))
    return lkey(str(repo), int(number)) if repo and number else None


def same(row, repo, number):
    return row_key(row) == lkey(repo, number)


def read_rows(folder):
    path = Path(folder) / PRS_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError:
        return None
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    try:
        rows = json.loads(text).get("prs") or []
    except (ValueError, AttributeError):
        return None
    return [r for r in rows if isinstance(r, dict)]


def write_rows(folder, rows):
    path = Path(folder) / PRS_FILE
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(PRS_HEADER + json.dumps({"prs": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def watch_messages(prs, watched, now, previous):
    out = []
    vanished = []
    live = {lkey(p["repo"], p["number"]): p for p in prs}
    for key, tasks in watched.items():
        name = key.split("/")[-1]
        pr = live.get(key)
        if pr is None:
            if key in previous:
                vanished.append(key)
                out += [(t, f"監視していた PR {name} が、一覧から消えました。マージされたか、閉じられたようです。手順書を読んで、続きを進めてください。") for t in tasks]
            continue
        texts = [c["text"] for c in pr.get("changes", []) if c["epoch"] == now]
        if texts:
            out += [(t, f"監視していた PR {name} に変化がありました: {'、'.join(texts)}。手順書を読んで、続きを進めてください。") for t in tasks]
    return out, vanished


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
        self.notify = None
        self.work_root = "."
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
        watched = self.watched()
        with self.lock:
            if fetched is None:
                self.data.update(error=error, errored=started)
            else:
                actions = json.loads(json.dumps(self.data.get("actions") or {}))
                previous = {lkey(p["repo"], p["number"]) for p in self.data["prs"]}
                live_keys = {lkey(p["repo"], p["number"]) for p in fetched["prs"]}
                gone = [(p["repo"], p["number"]) for p in self.data["prs"] if lkey(p["repo"], p["number"]) not in live_keys]
                closed = dict(self.data.get("closed") or {})
                attach_actions(fetched["prs"], actions)
                now = int(time.time())
                attach_changes(fetched["prs"], self.data["prs"], now)
                fetched.update(fetched=started, error=None, actions=actions, closed=closed)
                self.data = fetched
                messages, vanished = watch_messages(fetched["prs"], watched, now, previous)
            self._save()
            if fetched is not None:
                for repo, number in gone:
                    self.record_closed(repo, number)
                for key in vanished:
                    self.clear_watch(key)
                for task, text in messages:
                    try:
                        if self.notify:
                            self.notify(task, text)
                    except Exception as e:
                        works.log("PR の通知に失敗", e)

    def lookup_closed(self, repo, number):
        try:
            info = json.loads(self._gh("pr", "view", str(number), "--repo", repo, "--json", "state,title,mergedAt"))
        except Exception as e:
            works.log("PR の結果の取得に失敗", e)
            return None
        if info.get("state") not in ("MERGED", "CLOSED"):
            return None
        return {"state": info["state"], "title": info.get("title") or "", "at": info.get("mergedAt") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    def record_closed(self, repo, number):
        found = self.lookup_closed(repo, number)
        if found is None:
            return
        with self.lock:
            self.data.setdefault("closed", {})[lkey(repo, number)] = found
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

    def live(self, repo, number):
        with self.lock:
            return any(p["repo"].lower() == repo.lower() and p["number"] == number for p in self.data["prs"])

    def folder(self, task):
        return Path(self.work_root) / task

    def edit_rows(self, task, change):
        folder = self.folder(task)
        if not folder.is_dir():
            return 404, "作業が見つかりません"
        with open(folder / LOCK, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            rows = read_rows(folder)
            if rows is None:
                return 500, ".prs.jsonc が読めません"
            result = change(rows)
            if result is not None:
                return result
            write_rows(folder, rows)
        return 200, None

    def add_pr(self, task, url):
        found = PR_URL.search(url or "")
        if not found:
            return 400, "GitHub の PR の URL ではありません"
        repo, number = found.group(1), int(found.group(2))
        if not self.live(repo, number):
            self.record_closed(repo, number)

        def change(rows):
            if any(same(r, repo, number) for r in rows):
                return None
            rows.append({"url": f"https://{found.group(0)}", "repo": repo, "number": number, "added": time.strftime("%Y-%m-%dT%H:%M:%S%z")})

        return self.edit_rows(task, change)

    def remove_pr(self, task, repo, number):
        def change(rows):
            rows[:] = [r for r in rows if not same(r, repo, number)]

        return self.edit_rows(task, change)

    def set_watch(self, task, repo, number, on):
        if on and not self.live(repo, number):
            return 400, "取得できていない PR は監視できません。自分が author の open な PR だけです"

        def change(rows):
            row = next((r for r in rows if same(r, repo, number)), None)
            if row is None:
                return 404, "この作業にその PR がありません"
            if on:
                row["watch"] = True
            else:
                row.pop("watch", None)

        return self.edit_rows(task, change)

    def watched(self):
        out = {}
        for path in sorted(Path(self.work_root).glob("*/.prs.jsonc")):
            for row in read_rows(path.parent) or []:
                key = row_key(row)
                if key and row.get("watch"):
                    out.setdefault(key, []).append(path.parent.name)
        return out

    def watched_counts(self):
        out = {}
        for tasks in self.watched().values():
            for t in tasks:
                out[t] = out.get(t, 0) + 1
        return out

    def clear_watch(self, key):
        for task in self.watched().get(key, []):
            repo, _, number = key.rpartition("#")
            self.set_watch(task, repo, int(number), False)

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


def task_links(work_root):
    links = {}
    for path in sorted(Path(work_root).glob("*/.prs.jsonc")):
        for row in read_rows(path.parent) or []:
            key = row_key(row)
            if key:
                links.setdefault(key, []).append(path.parent.name)
    return links


def stub(row, closed=None):
    key = row_key(row)
    repo, _, number = key.rpartition("#")
    return {
        "repo": row.get("repo") or repo, "number": int(number), "url": row.get("url") or f"https://github.com/{repo}/pull/{number}",
        "title": (closed or {}).get("title") or "まだ取得できていません", "stub": True, "merged": (closed or {}).get("state") == "MERGED", "closed": (closed or {}).get("state") == "CLOSED", "branch": "", "draft": False, "decision": None, "mergeable": "", "comments": 0, "unresolved": 0,
        "updated": "", "ci": {"state": "", "pending": 0, "failed": []}, "changes": [], "tasks": [],
    }


def with_tasks(data, work_root, task=""):
    links = task_links(work_root)
    prs = [dict(p, tasks=links.get(lkey(p["repo"], p["number"]), [])) for p in data.get("prs", [])]
    out = dict(data)
    if task:
        out["scope"] = {"task": task, "total": len(prs)}
        rows = read_rows(Path(work_root) / task) or []
        flags = {row_key(r): bool(r.get("watch")) for r in rows}
        prs = [dict(p, watching=flags.get(lkey(p["repo"], p["number"]), False)) for p in prs if task in p["tasks"]]
        have = {lkey(p["repo"], p["number"]) for p in prs}
        closed = data.get("closed") or {}
        prs += [dict(stub(r, closed.get(row_key(r))), tasks=[task], watching=False) for r in rows if row_key(r) and row_key(r) not in have]
    out["prs"] = prs
    return out
