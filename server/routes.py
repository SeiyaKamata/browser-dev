import base64
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import command_queue
import terminal
import archive
import timeline
import prs
import works
from http_server import COOKIE_MAX_AGE, HOST, MAX_BODY, BaseHandler, same
from snapshot import list_works, overview, read_small, work_detail

WORK_DETAIL = re.compile(r"^/api/works/([^/]+)$")
WORK_PRS = re.compile(r"^/api/works/([^/]+)/prs$")
WORK_PRS_OP = re.compile(r"^/api/works/([^/]+)/prs/(watch|add|act)$")
WORK_PRS_CANDIDATES = re.compile(r"^/api/works/([^/]+)/prs/candidates$")
WORK_API = re.compile(r"^/api/works/([^/]+)/(comments|interrupt|cancel|send-now|permission)$")
WORK_EXTRA = re.compile(r"^/api/works/([^/]+)/(model|title|reviewers|attach|timeline|archive)(?:/([A-Za-z0-9_-]{1,64}))?$")
PTY_POST = re.compile(r"^/api/pty/([A-Za-z0-9_-]{1,64})/(input|resize|kill)$")
PTY_STREAM = re.compile(r"^/api/pty/([A-Za-z0-9_-]{1,64})/stream$")
MAX_ATTACH = 15 * 1024 * 1024
MAX_PTY_BODY = 128 * 1024
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp"}
BOARD_COLUMNS = ["進行中", "待ち", "完了"]
PRESET_ORIGIN = "画面"
LOGIN_PAGE = """<!doctype html><meta charset="utf-8"><title>browser-dev ログイン</title>
<style>body{font:16px/1.7 system-ui,sans-serif;max-width:560px;margin:80px auto;padding:0 20px}input{width:100%;padding:8px;font:inherit;box-sizing:border-box}button{margin-top:12px;padding:8px 16px;font:inherit}#msg{color:#cf222e}</style>
<h1>browser-dev</h1>
<p>ログインが必要です。トークンを貼ってください。トークンは <code>~/.local/state/browser-dev/token</code> にあります。</p>
<input id="t" type="password" autocomplete="off" placeholder="トークン"><button id="go">ログイン</button><p id="msg"></p>
<script>
const go = async () => {
  const t = document.getElementById("t").value.trim() || location.hash.slice(1);
  const r = await fetch("/api/login", { method: "POST", headers: { "X-Token": t, "Content-Type": "application/json" }, body: "{}" });
  if (r.ok) { location.href = "/"; return; }
  document.getElementById("msg").textContent = "トークンが違います";
};
document.getElementById("go").onclick = go;
document.getElementById("t").onkeydown = (e) => { if (e.key === "Enter") go(); };
if (location.hash.length > 1) go();
</script>
"""


class Routes:
    def do_GET(self):
        if not self.gate(False):
            return
        url = urlparse(self.path)
        if url.path == "/login":
            return self.login(url)
        if self.scope == "app" and url.path in ("/terminal", "/miniterm.js", "/favicon.svg"):
            name, ctype = {"/terminal": ("terminal.html", "text/html; charset=utf-8"), "/miniterm.js": ("miniterm.js", "application/javascript"), "/favicon.svg": ("favicon.svg", "image/svg+xml")}[url.path]
            extra = [("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'self'"), ("X-Frame-Options", "SAMEORIGIN")] if name.endswith(".html") else []
            return self.send_bytes(200, (self.web_dir / name).read_bytes(), ctype, extra)
        if self.scope == "app" and url.path == "/":
            if self.cookie_ok():
                return self.serve_file("index.html", web=True)
            return self.send_bytes(200, LOGIN_PAGE.encode(), "text/html; charset=utf-8", [("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'")])
        if url.path == "/favicon.ico":
            return self.send_bytes(204, b"", "image/x-icon")
        if self.scope == "app" and url.path.startswith("/assets/") and ".." not in url.path:
            return self.serve_file(unquote(url.path)[1:])
        if not self.cookie_ok():
            self.audit("reject", why="token", path=url.path)
            return self.send_json(401, {"error": "unauthorized"})
        path = unquote(url.path)
        if path.startswith("/_work/"):
            return self.serve_file(path[len("/_work/"):])
        if path.startswith("/api/"):
            return self.api_get(path)
        if self.scope == "app" and path == "/index.html":
            return self.serve_file("index.html", web=True)
        if self.scope == "app" and path.startswith("/ui/"):
            return self.serve_file(path[1:])
        self.send_json(404, {"error": "not found"})

    def api_get(self, path):
        if path == "/api/events":
            return self.stream_events()
        m = WORK_API.match(path)
        if m and m.group(2) == "comments":
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            return self.send_json(200, {"comments": works.read_comments(folder)})
        m = WORK_PRS.match(path)
        if m:
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            return self.send_json(200, prs.with_tasks(self.prs.snapshot(), self.work_root, m.group(1)))
        m = WORK_PRS_CANDIDATES.match(path)
        if m:
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            mine = {prs.lkey(p["repo"], p["number"]) for p in prs.with_tasks(self.prs.snapshot(), self.work_root, m.group(1))["prs"]}
            rest = [{"repo": p["repo"], "number": p["number"], "title": p["title"], "url": p["url"]} for p in self.prs.snapshot()["prs"] if prs.lkey(p["repo"], p["number"]) not in mine]
            return self.send_json(200, {"prs": rest})
        m = WORK_EXTRA.match(path)
        if m and m.group(2) == "timeline":
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            try:
                return self.send_json(200, timeline.load(folder))
            except timeline.TimelineError as e:
                return self.send_json(e.status, {"error": e.message})
        if path == "/api/config":
            return self.send_json(200, {"appPort": self.port, "artifactPort": self.artifact_port, "workRoot": self.root_str, "scope": self.scope})
        m = WORK_DETAIL.match(path)
        if m:
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            detail = work_detail(self.manager, folder)
            if self.scope != "app" and detail.get("state"):
                detail["state"] = {**detail["state"], "permissions": [], "progress": []}
            return self.send_json(200, detail)
        m = WORK_EXTRA.match(path)
        if m and m.group(2) == "reviewers" and not m.group(3):
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            return self.send_json(200, {"reviewers": works.read_reviewers(folder), "candidates": works.candidate_reviewers(self.settings_path)})
        if m and m.group(2) == "model" and not m.group(3):
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            model, effort = works.read_model(folder)
            return self.send_json(200, {"model": model, "effort": effort})
        if self.scope != "app":
            return self.send_json(403, {"error": "ui only"})
        if self.ui_get(path):
            return
        if path == "/api/overview":
            return self.send_json(200, overview(self.manager, self.work_root, parse_qs(urlparse(self.path).query).get("light") == ["1"], len(self.queue.list()) if self.queue else 0, self.queue.counts() if self.queue else {}, self.prs.watched_counts() if self.prs else {}))
        if path == "/api/works":
            return self.send_json(200, {"items": list_works(self.manager, works.CFG.work_root), "draining": self.manager.draining})
        if path == "/api/health":
            return self.send_json(200, {"ok": True, "draining": self.manager.draining, "busy": self.manager.busy_names()})
        self.send_json(404, {"error": "not found"})

    def ui_get(self, path):
        url = urlparse(self.path)
        if path == "/api/usage":
            return self.send_json(200, read_small(self.work_root / ".usage.json")) or True
        if path == "/api/skills":
            return self.send_json(200, read_small(self.work_root / ".skills.json")) or True
        if path == "/api/board":
            return self.send_json(200, read_small(self.work_root / "board.json")) or True
        if path == "/api/prs":
            task = parse_qs(url.query).get("task", [""])[0]
            return self.send_json(200, prs.with_tasks(self.prs.snapshot(), self.work_root, task)) or True
        stream = PTY_STREAM.match(path)
        if stream:
            self.stream_pty(stream.group(1))
            return True
        if path in ("/api/queue", "/api/queue/log", "/api/queue/history", "/api/queue/presets"):
            if self.queue is None:
                return self.send_json(404, {"error": "queue disabled"}) or True
            if path == "/api/queue":
                return self.send_json(200, {"items": self.queue.list()}) or True
            if path == "/api/queue/presets":
                return self.send_json(200, {"items": [{"key": k, "label": v["label"], "body": v["body"]} for k, v in self.presets.items()]}) or True
            if path == "/api/queue/history":
                try:
                    limit = int(parse_qs(url.query).get("limit", ["30"])[0])
                except ValueError:
                    limit = 30
                return self.send_json(200, {"items": self.queue.history(limit)}) or True
            try:
                ident = parse_qs(url.query).get("id", [""])[0]
                return self.send_json(200, self.queue.log(ident)) or True
            except command_queue.QueueError as e:
                return self.send_json(e.status, {"error": e.message}) or True
        return False

    def stream_pty(self, sid):
        try:
            session = self.sessions.get(sid)
        except terminal.PtyError as e:
            return self.send_json(e.status, {"error": e.message})
        try:
            offset = max(0, int(self.headers.get("Last-Event-ID", "0")))
        except ValueError:
            offset = 0
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                data, offset, exited, code = session.read_from(offset, 15)
                if data:
                    self.wfile.write(f"id: {offset}\ndata: {base64.b64encode(data).decode()}\n\n".encode())
                elif exited:
                    self.wfile.write(f"event: exit\ndata: {code}\n\n".encode())
                    self.wfile.flush()
                    return
                else:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return

    def ui_post(self, path, body):
        if path == "/api/board":
            if not all(isinstance(k, str) and v in BOARD_COLUMNS for k, v in body.items()):
                return self.send_json(400, {"error": "bad board"})
            works.write_json_atomic(str(self.work_root / "board.json"), body)
            works.HUB.publish(kind="board")
            return self.send_json(200, {"ok": True})
        if path == "/api/works/new":
            title, repo = body.get("title"), body.get("repo", "")
            if not (isinstance(title, str) and isinstance(repo, str)):
                return self.send_json(400, {"error": "bad request"})
            name = works.create_work(title.strip(), repo.strip(), works.read_template(self.settings_path))
            if not name:
                return self.send_json(400, {"error": "title required"})
            self.audit("work-new", name=name)
            works.HUB.publish(kind="meta")
            return self.send_json(200, {"ok": True, "name": name})
        if path == "/api/queue/preset":
            key = body.get("key")
            preset = self.presets.get(key) if isinstance(key, str) else None
            if preset is None:
                self.audit("reject", why="unknown_preset", key=str(key)[:80])
                return self.send_json(404, {"error": "unknown preset"})
            try:
                result = self.queue.add(preset["body"], preset["origin"])
            except command_queue.QueueError as e:
                return self.send_json(e.status, {"error": e.message})
            self.audit("queue_preset", key=key, id=result["id"])
            return self.send_json(200, result)
        if path in ("/api/queue/run", "/api/queue/reject"):
            action = "run" if path.endswith("/run") else "reject"
            item_id, sha = body.get("id"), body.get("sha")
            try:
                result = self.queue.run(item_id, sha) if action == "run" else self.queue.reject(item_id, sha, body.get("reason", ""))
            except command_queue.QueueError as e:
                self.audit("queue_reject", action=action, id=str(item_id)[:80], why=e.message)
                return self.send_json(e.status, {"error": e.message})
            self.audit(f"queue_{action}", id=item_id, pane=result["pane"], sha=sha[:12])
            return self.send_json(200, result)
        if path == "/api/queue/run-pty":
            item_id, sha = body.get("id"), body.get("sha")
            try:
                cols, rows = terminal.clamp_size(body.get("cols"), body.get("rows"))
                result = self.queue.run_pty(item_id, sha, lambda argv: self.sessions.create(argv, cols, rows, str(Path.home())))
            except (command_queue.QueueError, terminal.PtyError) as e:
                self.audit("queue_reject", action="run_pty", id=str(item_id)[:80], why=e.message)
                return self.send_json(e.status, {"error": e.message})
            self.audit("queue_run_pty", id=item_id, pane=result["pane"], sha=sha[:12], session=result["session"][:8])
            return self.send_json(200, result)
        if path == "/api/pty/shell":
            try:
                cols, rows = terminal.clamp_size(body.get("cols"), body.get("rows"))
                session = self.sessions.create(["zsh", "-il"], cols, rows, str(Path.home()), persistent=True)
            except terminal.PtyError as e:
                self.audit("reject", why=e.message, path=path)
                return self.send_json(e.status, {"error": e.message})
            self.audit("pty_shell", session=session.id[:8])
            return self.send_json(200, {"session": session.id})
        if path == "/api/queue/add":
            text = body.get("body")
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                return self.send_json(400, {"error": "bad command"})
            try:
                result = self.queue.add(text if text.endswith("\n") else text + "\n", PRESET_ORIGIN)
            except command_queue.QueueError as e:
                return self.send_json(e.status, {"error": e.message})
            self.audit("queue_add", id=result["id"], chars=len(text))
            return self.send_json(200, result)
        m = PTY_POST.match(path)
        if m:
            sid, action = m.groups()
            try:
                session = self.sessions.get(sid)
                if action == "input":
                    data = body.get("data")
                    if not isinstance(data, str):
                        return self.send_json(400, {"error": "bad request"})
                    session.write(data.encode("utf-8"))
                elif action == "resize":
                    session.resize(*terminal.clamp_size(body.get("cols"), body.get("rows")))
                else:
                    session.kill()
                    self.audit("pty_kill", session=sid[:8])
            except terminal.PtyError as e:
                return self.send_json(e.status, {"error": e.message})
            return self.send_json(200, {"ok": True})
        if path == "/api/drain":
            self.manager.draining = True
            self.audit("drain", busy=self.manager.busy_names())
            return self.send_json(200, {"ok": True, "busy": self.manager.busy_names()})
        self.send_json(404, {"error": "not found"})

    def work_extra(self, folder, name, kind, ident, body):
        if kind == "timeline":
            try:
                result = timeline.apply(folder, body.get("ops"), "human")
            except timeline.TimelineError as e:
                return self.send_json(e.status, {"error": e.message, **e.extra})
            self.audit("timeline", work=name, ops=len(body["ops"]), rev=result["rev"])
            return self.send_json(200, result)
        if kind == "reviewers":
            names = body.get("reviewers")
            if not isinstance(names, list):
                return self.send_json(400, {"error": "reviewers required"})
            saved = works.set_reviewers(folder, names)
            self.audit("reviewers", work=name, count=len(saved))
            return self.send_json(200, {"reviewers": saved})
        if kind == "archive":
            try:
                count = archive.move(folder, body.get("names"), bool(body.get("restore")))
            except archive.ArchiveError as e:
                return self.send_json(e.status, {"error": e.message})
            self.audit("archive", work=name, count=count, restore=bool(body.get("restore")))
            return self.send_json(200, {"ok": True, "count": count})
        if kind == "model":
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            model = body.get("model") if body.get("model") in works.MODELS else ""
            effort = body.get("effort") if body.get("effort") in works.EFFORTS else ""
            works.write_json_atomic(os.path.join(folder, works.MODEL_FILE), {"model": model, "effort": effort})
            self.audit("model", work=name, model=model, effort=effort)
            return self.send_json(200, {"model": model, "effort": effort})
        if kind == "title":
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            title = body.get("title")
            if not isinstance(title, str) or not title.strip():
                return self.send_json(400, {"error": "title required"})
            title = works.set_title(folder, title)
            self.audit("title", work=name, title=title)
            return self.send_json(200, {"title": title})
        if kind == "attach":
            ext = str(body.get("ext", "")).lower()
            try:
                raw = base64.b64decode(body.get("data", ""), validate=True)
            except ValueError:
                return self.send_json(400, {"error": "bad data"})
            if ext not in IMAGE_EXT or not raw or len(raw) > MAX_ATTACH:
                return self.send_json(400, {"error": "bad image"})
            directory = os.path.join(folder, ".attach")
            os.makedirs(directory, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            filename = f"{stamp}-{secrets.token_hex(2)}.{'jpg' if ext == 'jpeg' else ext}"
            path = os.path.join(directory, filename)
            with open(path, "wb") as f:
                f.write(raw)
            self.audit("attach", work=name, bytes=len(raw))
            return self.send_json(200, {"path": path})
        return self.send_json(404, {"error": "not found"})

    def handle_post(self):
        if not self.gate(True):
            return
        path = unquote(urlparse(self.path).path)
        if path == "/api/login" and self.scope == "app":
            self.read_body()
            if not same(self.headers.get("X-Token", ""), self.token):
                self.audit("reject", why="token", path=path)
                return self.send_json(401, {"error": "unauthorized"})
            self.audit("login")
            return self.send_json(200, {"ok": True}, [("Set-Cookie", f"{self.cookie_name}={self.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={COOKIE_MAX_AGE}")])
        if not self.cookie_ok():
            self.audit("reject", why="token", path=self.path)
            return self.send_json(401, {"error": "unauthorized"})
        limit = MAX_ATTACH * 2 if path.endswith("/attach") else MAX_PTY_BODY if path.startswith("/api/pty/") else MAX_BODY
        body = self.read_body(limit)
        if body is None:
            return
        if path == "/api/prs/action":
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            repo, number, action = body.get("repo"), body.get("number"), body.get("action")
            if not (isinstance(repo, str) and isinstance(number, int) and action in prs.ACTIONS):
                return self.send_json(400, {"error": "bad request"})
            status, message = self.prs.act(repo, number, action)
            self.audit("pr-action", repo=repo, number=number, action=action, status=status)
            return self.send_json(status, {"ok": status == 200, "error": message})
        m = WORK_PRS_OP.match(path)
        if m:
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            task, op = os.path.basename(folder), m.group(2)
            repo, number = body.get("repo"), body.get("number")
            if op == "add":
                if not isinstance(body.get("url"), str):
                    return self.send_json(400, {"error": "bad request"})
                status, message = self.prs.add_pr(task, body["url"].strip())
            elif not (isinstance(repo, str) and isinstance(number, int)):
                return self.send_json(400, {"error": "bad request"})
            elif op == "act":
                if body.get("action") not in ("ai_review", "ready", "merge"):
                    return self.send_json(400, {"error": "bad request"})
                status, message = self.prs.act(repo, number, body["action"], works.read_reviewers(folder))
                self.audit("pr-action", repo=repo, number=number, action=body["action"], status=status)
            elif isinstance(body.get("on"), bool):
                status, message = self.prs.set_watch(task, repo, number, body["on"])
            else:
                return self.send_json(400, {"error": "bad request"})
            self.audit("pr-" + op, task=task, status=status)
            return self.send_json(status, {"ok": status == 200, "error": message})
        m = WORK_API.match(path) or WORK_EXTRA.match(path)
        if m:
            folder = self.manager.resolve(m.group(1))
            if not folder:
                return self.send_json(404, {"error": "unknown work"})
            if m.re is WORK_EXTRA:
                return self.work_extra(folder, m.group(1), m.group(2), m.group(3), body)
            if m.group(2) == "comments":
                text = body.get("text")
                if not isinstance(text, str) or not text.strip():
                    return self.send_json(400, {"error": "text required"})
                file = body.get("file") if isinstance(body.get("file"), str) and body.get("file") else "index.html"
                quote = body.get("quote") if isinstance(body.get("quote"), str) and body.get("quote") else "会話"
                entry = works.append_comment(folder, {"file": file, "quote": quote, "text": text, "status": "open"})
                self.audit("comment", work=m.group(1), chars=len(text))
                threading.Thread(target=self.manager.kick, args=(m.group(1),), daemon=True).start()
                return self.send_json(200, {"ok": True, "created": entry["created"]})
            if m.group(2) == "cancel":
                created = body.get("created")
                if not isinstance(created, str) or not created:
                    return self.send_json(400, {"error": "created required"})
                result = self.manager.work(folder).cancel_comment(created)
                self.audit("cancel", work=m.group(1), result=result)
                return self.send_json(200, {"ok": True, "result": result})
            if m.group(2) == "send-now":
                created = body.get("created")
                if not isinstance(created, str) or not created:
                    return self.send_json(400, {"error": "created required"})
                result = self.manager.work(folder).send_now(created)
                self.audit("send-now", work=m.group(1), result=result)
                return self.send_json(200 if result == "sent" else 409, {"ok": result == "sent", "result": result})
            if m.group(2) == "permission":
                if self.scope != "app":
                    self.audit("reject", why="scope", path=path)
                    return self.send_json(403, {"error": "ui only"})
                rid, allow = body.get("id"), body.get("allow")
                if not isinstance(rid, str) or not isinstance(allow, bool):
                    return self.send_json(400, {"error": "id and allow required"})
                ok = self.manager.work(folder).answer_permission(rid, allow)
                self.audit("permission", work=m.group(1), allow=allow, ok=ok)
                return self.send_json(200 if ok else 409, {"ok": ok})
            file = body.get("file") or "index.html"
            quote = body.get("quote") or "会話"
            result = self.manager.work(folder).request_interrupt((file, quote))
            self.audit("interrupt", work=m.group(1), result=result)
            return self.send_json(200, {"ok": True, "result": result})
        if self.scope != "app":
            self.audit("reject", why="scope", path=path)
            return self.send_json(403, {"error": "ui only"})
        return self.ui_post(path, body)


def make_handler(app):
    work_root = Path(app["work_root"]).resolve()
    web_dir = Path(app["web_dir"]).resolve()
    port, artifact_port = app["port"], app["artifact_port"]
    attrs = dict(
        port=port, artifact_port=artifact_port, token=app["token"], manager=app["manager"],
        work_root=work_root, root_str=str(work_root), web_dir=web_dir,
        hosts={f"{name}:{p}": scope for name in dict.fromkeys([HOST, *app.get("allow_hosts", [])]) for p, scope in ((port, "app"), (artifact_port, "artifacts"))},
        ports={port: "app", artifact_port: "artifacts"},
        cookie_name="bdev_token", queue=app["queue"], sessions=app["sessions"], presets=app["presets"], prs=app["prs"],
        audit_path=app["audit"], settings_path=app["settings"],
    )
    return type("Handler", (Routes, BaseHandler), attrs)
