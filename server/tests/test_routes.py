"""受け口ごと、画面側と成果物側ごとの結果を固定する。権限の変化に気づくためのもの。

正解を作り直すときは UPDATE_ROUTES=1 を付けて走らせ、差分を読んでから残す。
"""
import base64
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from test_server import TOKEN, Server, make_root

EXPECTED = Path(__file__).resolve().parent / "route_matrix.json"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()


def requests(work):
    gets = ["/api/events-none", "/api/config", "/api/health", "/api/works", "/api/overview", "/api/usage", "/api/skills", "/api/board", "/api/prs",
            "/api/queue", "/api/queue/log?id=none", "/api/queue/history", "/api/queue/history?limit=x", "/api/queue/presets",
            "/api/pty/none/stream", "/api/pty/shells", "/api/pty/none/busy", "/api/nope", "/nope"]
    for name in (work, "20990101_0000_x_none"):
        base = f"/api/works/{name}"
        gets += [base] + [f"{base}/{k}" for k in ("comments", "prs", "prs/candidates", "timeline", "reviewers", "reviewers/x", "model", "model/x", "title", "attach", "archive", "permission", "interrupt", "cancel", "send-now", "nope")]
    posts = [("/api/board", {"a": "待ち"}), ("/api/board", {"a": "x"}), ("/api/works/new", {}), ("/api/works/new", {"title": " "}),
             ("/api/queue/preset", {"key": "none"}), ("/api/queue/run", {"id": "none", "sha": "0"}), ("/api/queue/reject", {"id": "none", "sha": "0"}),
             ("/api/queue/run-pty", {"id": "none", "sha": "0"}), ("/api/queue/add", {}), ("/api/pty/none/input", {"data": "x"}),
             ("/api/pty/none/resize", {}), ("/api/pty/none/kill", {}), ("/api/prs/action", {}), ("/api/prs/action", {"repo": "o/r", "number": 1, "action": "x"}),
             ("/api/login", {}), ("/api/nope", {})]
    for name in (work, "20990101_0000_x_none"):
        base = f"/api/works/{name}"
        posts += [(f"{base}/comments", {}), (f"{base}/cancel", {}), (f"{base}/cancel", {"created": "none"}), (f"{base}/send-now", {}), (f"{base}/send-now", {"created": "none"}),
                  (f"{base}/permission", {}), (f"{base}/permission", {"id": "none", "allow": True}), (f"{base}/interrupt", {}),
                  (f"{base}/rewind", {}), (f"{base}/rewind", {"created": "none", "files": False}),
                  (f"{base}/model", {}), (f"{base}/model", {"model": "haiku", "effort": "low"}), (f"{base}/title", {}), (f"{base}/title", {"title": "改名"}),
                  (f"{base}/reviewers", {}), (f"{base}/reviewers", {"reviewers": []}), (f"{base}/attach", {"ext": "x", "data": "!"}), (f"{base}/attach", {"ext": "exe", "data": PNG}),
                  (f"{base}/attach", {"ext": "png", "data": PNG}), (f"{base}/timeline", {}), (f"{base}/timeline", {"ops": [{"op": "add", "title": "t"}]}),
                  (f"{base}/archive", {}), (f"{base}/prs/watch", {}), (f"{base}/prs/add", {}), (f"{base}/prs/act", {}),
                  (f"{base}/prs/act", {"repo": "o/r", "number": 1, "action": "x"}), (f"{base}/prs/watch", {"repo": "o/r", "number": 1}), (f"{base}/nope", {})]
    # drain は以後の claude の起動を止めるので、最後に置く
    posts.append(("/api/drain", {}))
    return [("GET", p, None) for p in gets] + [("POST", p, b) for p, b in posts]


class RouteMatrix(unittest.TestCase):
    def test_status_of_every_route_on_both_ports(self):
        tmp = tempfile.mkdtemp(prefix="routes-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        token = os.path.join(tmp, "token")
        fd = os.open(token, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        root, work = make_root(tmp)
        srv = Server(root, 18810, token, os.path.join(tmp, "audit.log"))
        self.addCleanup(srv.stop)
        got = {}
        for i, (method, path, body) in enumerate(requests(work)):
            for host in ("artifacts", "app"):
                status, data = srv.req(method, path, body, host=host)
                seen = [status]
                if isinstance(data, dict):
                    seen.append(data["error"] if "error" in data and data["error"] else sorted(data))
                got[f"{i:03d} {host} {method} {path} {json.dumps(body, ensure_ascii=False)}"] = seen
        if os.environ.get("UPDATE_ROUTES"):
            EXPECTED.write_text(json.dumps(got, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        self.assertEqual(got, json.loads(EXPECTED.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
