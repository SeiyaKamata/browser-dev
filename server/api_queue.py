"""依頼の待ちと、端末の受け口。"""
import base64
import re
from pathlib import Path
from urllib.parse import parse_qs

import command_queue
import terminal

PTY_POST = re.compile(r"^/api/pty/([A-Za-z0-9_-]{1,64})/(input|resize|kill)$")
PTY_STREAM = re.compile(r"^/api/pty/([A-Za-z0-9_-]{1,64})/stream$")
PTY_BUSY = re.compile(r"^/api/pty/([A-Za-z0-9_-]{1,64})/busy$")
PRESET_ORIGIN = "画面"


class QueueRoutes:
    def queue_get(self, path, url):
        stream = PTY_STREAM.match(path)
        if stream:
            self.stream_pty(stream.group(1))
            return True
        busy = PTY_BUSY.match(path)
        if busy:
            try:
                session = self.sessions.get(busy.group(1))
            except terminal.PtyError as e:
                return self.send_json(e.status, {"error": e.message}) or True
            return self.send_json(200, {"busy": session.busy()}) or True
        if path == "/api/pty/shells":
            return self.send_json(200, {"items": self.sessions.shells()}) or True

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

    def queue_post(self, path, body):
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
        self.send_json(404, {"error": "not found"})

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
