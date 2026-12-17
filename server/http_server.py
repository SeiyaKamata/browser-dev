import hmac
import html
import json
import mimetypes
import sys
import time
from pathlib import Path
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import works

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/html; charset=utf-8", ".html")

HOST = "127.0.0.1"
MAX_BODY = 1024 * 1024
COOKIE_MAX_AGE = 30 * 24 * 3600
WEB_FILES = ("comments.js",)
WORK_INDEX_TIMELINE = Path(__file__).resolve().parent.parent / "templates" / "work-index-timeline.html"


LOADER_TAG = '<script src="/_work/comments.js"></script>'


def inject_comment_loader(data):
    text = data.decode("utf-8", errors="replace")
    if "comments.js" in text or "ui/main.js" in text:
        return data
    at = text.lower().rfind("</body>")
    text = text + LOADER_TAG if at < 0 else text[:at] + LOADER_TAG + text[at:]
    return text.encode("utf-8")


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


class BaseHandler(BaseHTTPRequestHandler):
    server_version = "browser-dev"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def audit(self, event, **kw):
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, "peer": self.client_address[0], "scope": self.scope, **kw}
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    def send_bytes(self, status, data, ctype, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, body, extra=()):
        self.send_bytes(status, json.dumps(body, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

    def cookie_ok(self):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except Exception:
            return False
        morsel = jar.get(self.cookie_name)
        return morsel is not None and same(morsel.value, self.token)

    def host_name(self):
        return self.checked_host.rsplit(":", 1)[0]

    def own_origin(self):
        return f"http://{self.checked_host}"

    def gate(self, post):
        self.checked_host = self.headers.get("Host", "")
        self.scope = self.hosts.get(self.checked_host)
        if self.scope is None or self.ports.get(self.server.server_address[1]) != self.scope:
            self.scope = "?"
            self.audit("reject", why="host", host=self.headers.get("Host"))
            self.send_json(403, {"error": "forbidden host"})
            return False
        site = self.headers.get("Sec-Fetch-Site")
        if post:
            if self.headers.get("Origin") != self.own_origin():
                self.audit("reject", why="origin", origin=self.headers.get("Origin"), path=self.path)
                self.send_json(403, {"error": "forbidden origin"})
                return False
        elif site == "cross-site" and self.path.startswith("/api/"):
            self.send_json(403, {"error": "cross-site"})
            return False
        return True

    def login(self, url):
        query = url.query
        if not query.startswith("t=") or not same(unquote(query[2:]), self.token):
            self.audit("reject", why="token", path="/login")
            return self.send_json(401, {"error": "unauthorized"})
        self.audit("login")
        dest = "/" if self.scope == "app" else "/_work/"
        self.send_bytes(302, b"", "text/plain", [
            ("Location", dest),
            ("Set-Cookie", f"{self.cookie_name}={self.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={COOKIE_MAX_AGE}"),
        ])

    def virtual_page(self, rel):
        parts = [p for p in rel.split("/") if p]
        if not parts or parts == ["index.html"]:
            url = html.escape(f"http://{self.host_name()}:{self.port}/")
            return (
                '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>作業置き場</title>'
                f'<meta http-equiv="refresh" content="0;url={url}"></head><body><p><a href="{url}">作業の一覧を開く</a></p></body></html>'
            ).encode("utf-8")
        if len(parts) == 2 and parts[1] in ("index-timeline.html", "work-index-timeline.html") and not parts[0].startswith(".") and (self.work_root / parts[0]).is_dir():
            return WORK_INDEX_TIMELINE.read_bytes()
        return None

    def serve_file(self, rel, web=False):
        if not web and rel in ("", "index.html"):
            return self.send_bytes(200, self.virtual_page(rel), "text/html; charset=utf-8")
        base = self.web_dir if web or rel in WEB_FILES or rel.startswith(("assets/", "ui/")) else self.work_root
        target = (base / rel).resolve()
        if target != base and base not in target.parents:
            return self.send_json(403, {"error": "outside"})
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            page = self.virtual_page(rel)
            if page is None:
                return self.send_json(404, {"error": "not found"})
            return self.send_bytes(200, page, "text/html; charset=utf-8")
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        data = target.read_bytes()
        if base is self.work_root and ctype.startswith("text/html"):
            data = inject_comment_loader(data)
        self.send_bytes(200, data, ctype)

    def stream_events(self):
        try:
            after = int(self.headers.get("Last-Event-ID", "0") or 0)
        except ValueError:
            after = 0
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if after == 0:
            after = works.HUB.seq
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while not self.manager.stopping.is_set():
                items = works.HUB.wait(after, 15)
                if not items:
                    self.wfile.write(b": keepalive\n\n")
                for n, event in items:
                    after = n
                    if self.scope != "app" and event.get("kind") == "state":
                        event = {**event, "state": {**event["state"], "permissions": [], "progress": []}}
                    self.wfile.write(f"id: {n}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return

    def read_body(self, limit=MAX_BODY):
        self.body_read = True
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "bad length"})
            return None
        if length < 0 or length > limit:
            self.send_json(413, {"error": "bad body size"})
            return None
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            self.send_json(415, {"error": "json only"})
            return None
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise TypeError
            return body
        except (ValueError, TypeError):
            self.send_json(400, {"error": "bad request"})
            return None

    def do_POST(self):
        self.body_read = False
        try:
            self.handle_post()
        finally:
            if not self.body_read and self.headers.get("Content-Length", "0") not in ("", "0"):
                self.close_connection = True

    def do_PUT(self):
        self.do_POST()
