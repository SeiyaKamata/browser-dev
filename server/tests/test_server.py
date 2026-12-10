import http.client, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
TOKEN = "k" * 40


class Server:
    def __init__(self, root, port, token_file, audit, qroot=None):
        cmd = [sys.executable, "-I", f"{SERVER}/main.py", "--port", str(port), "--work-root", root, "--cwd", root,
               "--token-file", token_file, "--audit", audit, "--claude", f"{sys.executable} {HERE}/fake_claude.py",
               "--queue-root", qroot or os.path.join(os.path.dirname(root), "queue"), "--notify", f"{HERE}/fake_notify.sh", "--prs-interval", "0", "--state-dir", os.path.join(os.path.dirname(root), "state"),
               "--web-dir", os.path.join(os.path.dirname(root), "shared")]
        self.port = port
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(50):
            if self.proc.poll() is not None:
                raise RuntimeError(self.proc.stdout.read())
            try:
                http.client.HTTPConnection("127.0.0.1", port, timeout=1).request("GET", "/api/health", headers={"Host": f"127.0.0.1:{port}"})
                break
            except OSError:
                time.sleep(0.1)

    def req(self, method, path, body=None, host="app", origin="same", cookie=True, timeout=10):
        port = self.port if host == "app" else self.port + 1
        h = {"Host": f"127.0.0.1:{port}"}
        if cookie:
            h["Cookie"] = f"bdev_token={TOKEN}"
        if origin == "same":
            origin = f"http://127.0.0.1:{port}"
        if origin and method != "GET":
            h["Origin"] = origin
        data = None
        if isinstance(body, bytes):
            data = body
            h["Content-Type"] = "application/octet-stream"
        elif body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def make_root(tmp, name="sandbox"):
    root = os.path.join(tmp, name)
    work = os.path.join(root, "20260101_0000_x_task")
    os.makedirs(work)
    open(os.path.join(work, "work.jsonc"), "w").write('{"title": "試験の作業", "status": "in_progress"}')
    open(os.path.join(work, "index.html"), "w").write('<html><body>hi<script src="../comments.js"></script></body></html>')
    shared = os.path.join(tmp, "shared")
    shutil.copytree(os.path.join(SERVER, "web"), shared, dirs_exist_ok=True)
    open(os.path.join(shared, "comments.js"), "w").write("window.x=1")
    os.makedirs(os.path.join(shared, "bridge"), exist_ok=True)
    open(os.path.join(shared, "bridge", "bridge.py"), "w").write("secret")
    open(os.path.join(shared, "index.html"), "w").write("<!doctype html><html><head><title>w</title></head><body>real-workspace</body></html>")
    open(os.path.join(shared, "prs.html"), "w").write("<!doctype html><html><head><title>p</title></head><body>real-prs</body></html>")
    open(os.path.join(root, ".prs.json"), "w").write('{"prs": [], "login": "me"}')
    os.symlink(os.path.join(shared, "bridge"), os.path.join(root, "bridge"))
    return root, "20260101_0000_x_task"


def wait(fn, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return None


class IdeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ide-test-")
        cls.token_file = os.path.join(cls.tmp, "token")
        fd = os.open(cls.token_file, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        cls.root, cls.work = make_root(cls.tmp)
        cls.srv = Server(cls.root, 18770, cls.token_file, os.path.join(cls.tmp, "audit.log"))

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def comments(self):
        return self.srv.req("GET", f"/api/works/{self.work}/comments")[1]["comments"]

    def test_01_login_and_auth(self):
        c = http.client.HTTPConnection("127.0.0.1", 18770)
        c.request("GET", f"/login?t={TOKEN}", headers={"Host": "127.0.0.1:18770"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 302)
        self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
        c.request("GET", "/login?t=bad", headers={"Host": "127.0.0.1:18770"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 401)
        self.assertEqual(self.srv.req("GET", "/api/works", cookie=False)[0], 401)
        c = http.client.HTTPConnection("127.0.0.1", 18770)
        c.request("GET", "/api/works", headers={"Host": "evil.example"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 403)

    def test_02_host_split(self):
        self.assertEqual(self.srv.req("GET", "/api/works")[0], 200)
        self.assertEqual(self.srv.req("GET", "/api/works", host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("POST", "/api/drain", {}, host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("GET", f"/api/works/{self.work}/comments", host="artifacts")[0], 200)

    def test_03_origin_required(self):
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "x"}, origin=None)[0], 403)
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "x"}, host="app", origin="http://127.0.0.1:18771")[0], 403)
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "x"}, host="artifacts", origin="http://127.0.0.1:18770")[0], 403)
        self.assertEqual(self.comments(), [])

    def test_04_static(self):
        s, body = self.srv.req("GET", f"/_work/{self.work}/index.html", host="artifacts")
        self.assertEqual(s, 200)
        self.assertIn(b"comments.js", body)
        self.assertEqual(self.srv.req("GET", "/_work/comments.js", host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("GET", "/_work/bridge/bridge.py", host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("GET", "/_work/%2e%2e/%2e%2e/etc/passwd", host="artifacts")[0], 403)

    def test_05_comment_gets_reply(self):
        s, r = self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "hello"}, host="artifacts")
        self.assertEqual(s, 200)
        last = wait(lambda: next((c for c in reversed(self.comments()) if c["status"] == "done"), None))
        self.assertIsNotNone(last)
        self.assertEqual(last["text"], "echo: hello")
        listing = self.srv.req("GET", "/api/works")[1]["items"]
        self.assertEqual(listing[0]["title"], "試験の作業")
        self.assertTrue(wait(lambda: self.srv.req("GET", "/api/works")[1]["items"][0]["state"]["alive"]))

    def test_06_interrupt(self):
        before = len(self.comments())
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "SLEEP"})
        self.assertTrue(wait(lambda: self.srv.req("GET", "/api/works")[1]["items"][0]["state"]["working"]))
        time.sleep(0.5)
        s, r = self.srv.req("POST", f"/api/works/{self.work}/interrupt", {})
        self.assertEqual(r["result"], "interrupting")
        done = wait(lambda: next((c for c in self.comments()[before:] if c["status"] == "done"), None))
        self.assertEqual(done["text"], "中断しました。")

    def permissions(self):
        row = next(i for i in self.srv.req("GET", "/api/works")[1]["items"] if i["name"] == self.work)
        return row["state"]["permissions"]

    def test_06a_permission_allow_and_deny(self):
        for allow, behavior in ((True, "allow"), (False, "deny")):
            self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "PERM"})
            pending = wait(lambda: self.permissions() or None)
            self.assertEqual(pending[0]["tool"], "Edit")
            self.assertEqual(pending[0]["old"], "a: 1")
            self.assertEqual(pending[0]["new"], "a: 2")
            s, _ = self.srv.req("POST", f"/api/works/{self.work}/permission", {"id": pending[0]["id"], "allow": True}, host="artifacts")
            self.assertEqual(s, 403)
            seen = self.srv.req("GET", f"/api/works/{self.work}", host="artifacts")[1]
            self.assertEqual(seen["state"]["permissions"], [])
            self.assertEqual(len(self.permissions()), 1)
            s, r = self.srv.req("POST", f"/api/works/{self.work}/permission", {"id": pending[0]["id"], "allow": allow})
            self.assertEqual((s, r["ok"]), (200, True))
            self.assertEqual(self.permissions(), [])
            done = wait(lambda: next((c for c in reversed(self.comments()) if c["status"] == "done" and c["text"] == "echo: perm:" + behavior), None))
            self.assertIsNotNone(done)
            self.assertTrue(any(c["text"].startswith("許可しました" if allow else "拒否しました") for c in self.comments()))
        s, r = self.srv.req("POST", f"/api/works/{self.work}/permission", {"id": "nope", "allow": True})
        self.assertEqual(s, 409)

    def test_06b_cancel_processing_keeps_queued(self):
        post = lambda text: self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": text})[1]["created"]
        slow = post("SLEEP")
        self.assertTrue(wait(lambda: slow in self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]["processing"]))
        skipped = post("skipped")
        kept = post("kept")
        state = self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]
        self.assertEqual(state["queued"], [skipped, kept])
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/cancel", {"created": skipped})[1]["result"], "cancelled")
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/cancel", {"created": slow})[1]["result"], "interrupting")
        replied = wait(lambda: next((c for c in self.comments() if c.get("text") == "echo: kept"), None))
        self.assertIsNotNone(replied)
        by_text = {c["text"]: c["status"] for c in self.comments() if c["text"] in ("SLEEP", "skipped", "kept")}
        self.assertEqual(by_text["SLEEP"], "cancelled")
        self.assertEqual(by_text["skipped"], "cancelled")
        self.assertTrue(wait(lambda: {c["text"]: c["status"] for c in self.comments()}.get("kept") == "answered"))
        self.assertFalse(any(c.get("text") == "echo: skipped" for c in self.comments()))

    def test_07_crash_is_isolated(self):
        before = len(self.comments())
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "CRASH"})
        done = wait(lambda: next((c for c in self.comments()[before:] if c["status"] == "done"), None))
        self.assertIn("失敗しました", done["text"])
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "again"})
        again = wait(lambda: next((c for c in self.comments() if c.get("text") == "echo: again"), None))
        self.assertIsNotNone(again)

    def test_08_events(self):
        c = http.client.HTTPConnection("127.0.0.1", 18770, timeout=10)
        c.request("GET", "/api/events", headers={"Host": "127.0.0.1:18770", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "evt"})
        seen = ""
        end = time.time() + 8
        while time.time() < end and '"kind": "comments"' not in seen:
            seen += r.fp.readline().decode()
        c.close()
        self.assertIn('"kind": "comments"', seen)


class Stage2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ide-s2-")
        cls.token_file = os.path.join(cls.tmp, "token")
        fd = os.open(cls.token_file, os.O_WRONLY | os.O_CREAT, 0o600); os.write(fd, TOKEN.encode()); os.close(fd)
        cls.root, cls.work = make_root(cls.tmp)
        cls.srv = Server(cls.root, 18773, cls.token_file, os.path.join(cls.tmp, "audit.log"))
        cls.folder = os.path.join(cls.root, cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_listener_and_host_must_match(self):
        c = http.client.HTTPConnection("127.0.0.1", 18774)
        c.request("GET", "/api/works", headers={"Host": "127.0.0.1:18773", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 403)

    def test_prs_endpoint_is_app_only(self):
        s, r = self.srv.req("GET", "/api/prs")
        self.assertEqual(s, 200)
        self.assertIn("prs", r)
        self.assertEqual(self.srv.req("GET", "/api/prs", host="artifacts")[0], 403)

    def test_work_detail_and_overview_and_config(self):
        s, r = self.srv.req("GET", f"/api/works/{self.work}", host="artifacts")
        self.assertEqual(s, 200)
        self.assertEqual((r["name"], r["title"]), (self.work, "試験の作業"))
        self.assertEqual((r["state"] or {"processing": []})["processing"], [])
        self.assertTrue(all(h["name"].endswith(".html") and h["name"] != "index.html" for h in r["html"]))
        self.assertEqual(self.srv.req("GET", "/api/works/nothing-here", host="artifacts")[0], 404)
        self.assertEqual(self.srv.req("GET", "/api/works/..%2F..%2Fetc", host="artifacts")[0] in (403, 404), True)
        s, r = self.srv.req("GET", "/api/overview")
        row = next(i for i in r["items"] if i["name"] == self.work)
        self.assertIn("work.jsonc", row["files"])
        self.assertIn("試験の作業", row["texts"]["work.jsonc"])
        s, r = self.srv.req("GET", "/api/overview?light=1")
        self.assertNotIn("texts", next(i for i in r["items"] if i["name"] == self.work))
        self.assertEqual(self.srv.req("GET", "/api/overview", host="artifacts")[0], 403)
        cfg = self.srv.req("GET", "/api/config", host="artifacts")[1]
        self.assertEqual((cfg["appPort"], cfg["artifactPort"], cfg["scope"]), (18773, 18774, "artifacts"))

    def test_work_without_index_gets_template(self):
        empty = os.path.join(self.root, "空の作業")
        os.makedirs(empty, exist_ok=True)
        c = http.client.HTTPConnection("127.0.0.1", 18774)
        for path in ("/_work/%E7%A9%BA%E3%81%AE%E4%BD%9C%E6%A5%AD/", "/_work/%E7%A9%BA%E3%81%AE%E4%BD%9C%E6%A5%AD/index.html"):
            c.request("GET", path, headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
            r = c.getresponse(); body = r.read()
            self.assertEqual(r.status, 200, path)
            self.assertIn(b"comments.js", body)

    def test_pr_list_page_and_api_per_work(self):
        task = "20260101_0000_x_task"
        with open(os.path.join(self.root, task, ".prs.jsonc"), "w") as f:
            f.write('{"prs": [{"url": "https://github.com/o/r/pull/1"}]}')
        c = http.client.HTTPConnection("127.0.0.1", 18774)
        c.request("GET", f"/_work/{task}/index-prs.html", headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); body = r.read()
        self.assertEqual(r.status, 200)
        self.assertIn("/prs".encode(), body)
        c.request("GET", f"/api/works/{task}/prs", headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); data = json.loads(r.read())
        self.assertEqual(r.status, 200)
        self.assertEqual(data["scope"]["task"], task)
        self.assertEqual([(p["number"], p["stub"]) for p in data["prs"]], [(1, True)])
        c.request("GET", "/api/works/nothing/prs", headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 404)

    def test_pr_add_remove_watch(self):
        task = "20260101_0000_x_task"
        base = f"/api/works/{task}/prs"
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://example.com/x"}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 200)
        s, data = self.srv.req("GET", base, host="artifacts")
        self.assertEqual([p["number"] for p in data["prs"] if p["number"] == 7], [7])
        self.assertEqual(self.srv.req("POST", base + "/watch", {"repo": "o/r", "number": 7, "on": True}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/watch", {"repo": "o/r", "number": "7", "on": True}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/act", {"repo": "o/r", "number": 7, "action": "nuke"}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/act", {"repo": "o/r", "number": 7, "action": "merge"}, host="artifacts")[0], 404)
        self.assertEqual(self.srv.req("POST", base + "/remove", {"repo": "o/r", "number": 7}, host="artifacts")[0], 200)
        s, data = self.srv.req("GET", base, host="artifacts")
        self.assertEqual([p["number"] for p in data["prs"] if p["number"] == 7], [])
        self.assertEqual(self.srv.req("GET", base + "/candidates", host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("POST", "/api/works/nothing/prs/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 404)

    def test_timeline_api_and_page(self):
        task = "20260101_0000_x_task"
        s, page = self.srv.req("GET", f"/_work/{task}/index-timeline.html", host="artifacts")
        self.assertEqual(s, 200)
        s, page = self.srv.req("GET", f"/_work/{task}/work-index-timeline.html", host="artifacts")
        self.assertEqual(s, 200)
        s, doc = self.srv.req("GET", f"/api/works/{task}/timeline", host="artifacts")
        self.assertEqual((s, doc["items"]), (200, []))
        s, r = self.srv.req("POST", f"/api/works/{task}/timeline", {"ops": [{"op": "add", "title": "調査"}, {"op": "add", "title": "裏取り"}]}, host="artifacts")
        self.assertEqual(s, 200)
        s, doc = self.srv.req("GET", f"/api/works/{task}/timeline", host="artifacts")
        self.assertEqual([i["by"] for i in doc["items"]], ["human", "human"])
        s, r = self.srv.req("POST", f"/api/works/{task}/timeline", {"ops": [{"op": "set", "id": doc["items"][1]["id"], "item_rev": 99, "fields": {"title": "x"}}]}, host="artifacts")
        self.assertEqual(s, 409)
        self.assertEqual(self.srv.req("POST", "/api/works/nothing/timeline", {"ops": [{"op": "add", "title": "a"}]}, host="artifacts")[0], 404)

    def test_ui_modules_are_served(self):
        for host in ("artifacts", "app"):
            c = http.client.HTTPConnection("127.0.0.1", 18774 if host == "artifacts" else 18773)
            hdr = {"Host": f"127.0.0.1:{18774 if host == 'artifacts' else 18773}", "Cookie": f"bdev_token={TOKEN}"}
            path = "/_work/ui/main.js" if host == "artifacts" else "/ui/main.js"
            c.request("GET", path, headers=hdr)
            r = c.getresponse(); body = r.read()
            self.assertEqual(r.status, 200, path)
            self.assertIn("javascript", r.getheader("Content-Type"))
            c.request("GET", path.replace("main.js", "../server.py"), headers=hdr)
            r = c.getresponse(); r.read()
            self.assertIn(r.status, (403, 404))

    def test_comment_with_file_and_quote(self):
        s, r = self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "ここが分からない", "file": "設計.html", "quote": "引用した文"}, host="artifacts")
        self.assertEqual(s, 200)
        last = json.load(open(os.path.join(self.folder, "comments.jsonc")))["comments"][-1] if False else None
        c = self.srv.req("GET", f"/api/works/{self.work}/comments", host="artifacts")[1]["comments"]
        self.assertTrue(any(x["file"] == "設計.html" and x["quote"] == "引用した文" and x["status"] == "open" for x in c))

    def test_model(self):
        self.assertEqual(self.srv.req("PUT", f"/api/works/{self.work}/model", {"model": "opus", "effort": "high"})[1], {"model": "opus", "effort": "high"})
        self.assertEqual(self.srv.req("GET", f"/api/works/{self.work}/model")[1], {"model": "opus", "effort": "high"})
        self.assertEqual(json.load(open(os.path.join(self.folder, ".model.json"))), {"model": "opus", "effort": "high"})
        self.assertEqual(self.srv.req("PUT", f"/api/works/{self.work}/model", {"model": "evil"})[1], {"model": "", "effort": ""})
        self.assertEqual(self.srv.req("PUT", f"/api/works/{self.work}/model", {"model": "opus"}, host="artifacts")[0], 403)

    def test_attach(self):
        import base64
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n0000").decode()
        s, r = self.srv.req("POST", f"/api/works/{self.work}/attach", {"ext": "png", "data": png}, host="artifacts")
        self.assertEqual(s, 200)
        self.assertTrue(os.path.realpath(r["path"]).startswith(os.path.realpath(os.path.join(self.folder, ".attach"))) and os.path.isfile(r["path"]))
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/attach", {"ext": "sh", "data": png})[0], 400)
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/attach", {"ext": "png", "data": "!!"})[0], 400)

    def test_board_usage_skills(self):
        self.assertEqual(self.srv.req("PUT", "/api/board", {"a": "完了"})[0], 200)
        self.assertEqual(self.srv.req("PUT", "/api/board", {"a": "ほか"})[0], 400)
        self.assertEqual(self.srv.req("GET", "/api/board")[1], {"a": "完了"})
        self.assertEqual(self.srv.req("PUT", "/api/board", {"a": "完了"}, host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("GET", "/api/usage")[0], 200)

    def test_queue_run_and_reject_need_ui(self):
        qdir = os.path.join(self.tmp, "queue", "pending")
        os.makedirs(qdir, exist_ok=True)
        name = "20260101000000-sandbox.sh"
        open(os.path.join(qdir, name), "w").write("echo hello-from-queue\n")
        items = self.srv.req("GET", "/api/queue")[1]["items"]
        self.assertEqual(items[0]["id"], name)
        self.assertEqual(self.srv.req("GET", "/api/queue", host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("POST", "/api/queue/run", {"id": name, "sha": items[0]["sha"]}, host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("POST", "/api/queue/run", {"id": name, "sha": "0" * 64})[0], 409)
        s, r = self.srv.req("POST", "/api/queue/run", {"id": name, "sha": items[0]["sha"]})
        self.assertEqual(s, 200)
        log = wait(lambda: (lambda x: x if x[0] == 200 and "hello-from-queue" in x[1]["output"] else None)(self.srv.req("GET", f"/api/queue/log?id={name}")))
        self.assertIsNotNone(log)

    def test_pty(self):
        qdir = os.path.join(self.tmp, "queue", "pending")
        os.makedirs(qdir, exist_ok=True)
        name = "20260101000001-sandbox.sh"
        open(os.path.join(qdir, name), "w").write("echo pty-works\n")
        sha = next(i["sha"] for i in self.srv.req("GET", "/api/queue")[1]["items"] if i["id"] == name)
        s, r = self.srv.req("POST", "/api/queue/run-pty", {"id": name, "sha": sha, "cols": 80, "rows": 24})
        self.assertEqual(s, 200)
        c = http.client.HTTPConnection("127.0.0.1", 18773, timeout=10)
        c.request("GET", f"/api/pty/{r['session']}/stream", headers={"Host": "127.0.0.1:18773", "Cookie": f"bdev_token={TOKEN}"})
        resp = c.getresponse()
        import base64
        seen = b""
        end = time.time() + 8
        while time.time() < end and b"pty-works" not in seen:
            line = resp.fp.readline().decode()
            if line.startswith("data: ") and not line.startswith("data: 0"):
                try:
                    seen += base64.b64decode(line[6:].strip())
                except ValueError:
                    pass
        c.close()
        self.assertIn(b"pty-works", seen)

    def test_shell_session_takes_free_input(self):
        s, r = self.srv.req("POST", "/api/pty/shell", {"cols": 80, "rows": 24})
        self.assertEqual(s, 200)
        sid = r["session"]
        s, _ = self.srv.req("POST", f"/api/pty/{sid}/input", {"data": "echo shell-$((20+22))\n"})
        self.assertEqual(s, 200)
        c = http.client.HTTPConnection("127.0.0.1", 18773, timeout=20)
        c.request("GET", f"/api/pty/{sid}/stream", headers={"Host": "127.0.0.1:18773", "Cookie": f"bdev_token={TOKEN}"})
        resp = c.getresponse()
        import base64
        seen = b""
        end = time.time() + 15
        while time.time() < end and b"shell-42" not in seen.replace(b"$((20+22))", b""):
            line = resp.fp.readline().decode()
            if line.startswith("data: ") and not line.startswith("data: 0"):
                try:
                    seen += base64.b64decode(line[6:].strip())
                except ValueError:
                    pass
        c.close()
        self.srv.req("POST", f"/api/pty/{sid}/kill", {})
        self.assertIn(b"shell-42", seen.replace(b"$((20+22))", b""))
        self.assertEqual(self.srv.req("POST", "/api/pty/shell", {"cols": 1, "rows": 1})[0], 400)

    def test_overview_counts_pending_per_work(self):
        qdir = os.path.join(self.tmp, "queue", "pending")
        os.makedirs(qdir, exist_ok=True)
        for name in ("20260101000011-taskA.sh", "20260101000012-taskA.sh", "20260101000013-taskB.sh"):
            open(os.path.join(qdir, name), "w").write(name + "\n")
        s, r = self.srv.req("GET", "/api/overview?light=1")
        self.assertEqual(s, 200)
        self.assertEqual({k: v for k, v in r["counts"].items() if k.startswith("task")}, {"taskA": 2, "taskB": 1})
        for name in os.listdir(qdir):
            if "-task" in name:
                os.remove(os.path.join(qdir, name))

    def test_root_shows_login_then_workspace(self):
        c = http.client.HTTPConnection("127.0.0.1", 18773)
        c.request("GET", "/", headers={"Host": "127.0.0.1:18773"})
        r = c.getresponse(); body = r.read()
        self.assertEqual(r.status, 200)
        self.assertIn("/api/login".encode(), body)
        c.request("GET", "/", headers={"Host": "127.0.0.1:18773", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); body = r.read()
        self.assertEqual(r.status, 200)
        self.assertIn(b"real-workspace", body)

    def test_terminal_ui_and_login_header(self):
        c = http.client.HTTPConnection("127.0.0.1", 18773)
        c.request("GET", "/terminal", headers={"Host": "127.0.0.1:18773"})
        r = c.getresponse(); body = r.read()
        self.assertEqual(r.status, 200)
        self.assertIn(b"miniterm.js", body)
        self.assertIn("frame-ancestors 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "SAMEORIGIN")
        c.request("POST", "/api/login", body=b"{}", headers={"Host": "127.0.0.1:18773", "Origin": "http://127.0.0.1:18773", "Content-Type": "application/json", "X-Token": TOKEN})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 200)
        self.assertIn("bdev_token", r.getheader("Set-Cookie"))
        c.request("POST", "/api/login", body=b"{}", headers={"Host": "127.0.0.1:18773", "Origin": "http://127.0.0.1:18773", "Content-Type": "application/json", "X-Token": "bad"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 401)

    def test_external_writes_are_pushed(self):
        c = http.client.HTTPConnection("127.0.0.1", 18773, timeout=10)
        c.request("GET", "/api/events", headers={"Host": "127.0.0.1:18773", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse()
        time.sleep(1.5)
        subprocess.run([sys.executable, "-I", f"{SERVER}/comments_cli.py", "notice", self.folder, "外から書いた"], check=True)
        open(os.path.join(self.folder, "index.html"), "a").write("<!-- changed -->")
        seen = ""
        end = time.time() + 8
        while time.time() < end and not ('"kind": "comments"' in seen and '"kind": "doc"' in seen):
            seen += r.fp.readline().decode()
        c.close()
        self.assertIn('"kind": "comments"', seen)
        self.assertIn('"kind": "doc"', seen)


class DrainTest(unittest.TestCase):
    def test_drain_exits_when_idle(self):
        tmp = tempfile.mkdtemp(prefix="ide-drain-")
        try:
            tf = os.path.join(tmp, "token")
            fd = os.open(tf, os.O_WRONLY | os.O_CREAT, 0o600); os.write(fd, TOKEN.encode()); os.close(fd)
            root, work = make_root(tmp)
            srv = Server(root, 18791, tf, os.path.join(tmp, "a.log"))
            try:
                srv.req("POST", f"/api/works/{work}/comments", {"text": "SLEEP"})
                self.assertTrue(wait(lambda: srv.req("GET", "/api/health")[1]["busy"]))
                srv.req("POST", "/api/drain", {})
                time.sleep(2)
                self.assertIsNone(srv.proc.poll(), "処理中は終了しない")
                srv.req("POST", f"/api/works/{work}/interrupt", {})
                self.assertTrue(wait(lambda: srv.proc.poll() is not None, 10), "処理が終われば終了する")
            finally:
                srv.stop()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class RootPageTest(unittest.TestCase):
    def test_root_index_points_to_app_and_missing_work_index_gets_template(self):
        with tempfile.TemporaryDirectory(prefix="ide-page-") as tmp:
            root = os.path.join(tmp, "sandbox")
            os.makedirs(os.path.join(root, "20260102_0000_y_noindex"))
            shutil.copytree(os.path.join(SERVER, "web"), os.path.join(tmp, "shared"))
            tf = os.path.join(tmp, "token")
            fd = os.open(tf, os.O_WRONLY | os.O_CREAT, 0o600)
            os.write(fd, TOKEN.encode())
            os.close(fd)
            srv = Server(root, 18801, tf, os.path.join(tmp, "a.log"))
            try:
                s, body = srv.req("GET", "/_work/index.html", host="artifacts")
                self.assertEqual(s, 200)
                self.assertIn(b"http://127.0.0.1:18801/", body)
                self.assertEqual(srv.req("GET", "/_work/20260102_0000_y_noindex/index.html", host="artifacts")[0], 200)
            finally:
                srv.stop()


class PrsTest(unittest.TestCase):
    NODE = {
        "number": 7, "title": "t", "url": "http://x/7", "isDraft": True, "headRefName": "b", "headRefOid": "sha1", "updatedAt": "2026-01-01T00:00:00Z",
        "reviewDecision": None, "mergeable": "MERGEABLE", "repository": {"nameWithOwner": "o/r"}, "comments": {"totalCount": 1},
        "reviewThreads": {"nodes": [{"isResolved": False}, {"isResolved": True}]}, "latestReviews": {"nodes": []},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
            {"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "http://x/ci"}]}}}}]},
    }

    def make_gh(self, tmp):
        path = os.path.join(tmp, "gh")
        payload = json.dumps({"data": {"search": {"nodes": [self.NODE]}}})
        open(path, "w").write("#!/bin/sh\nif [ \"$2\" = user ]; then echo me; else cat <<'EOF'\n" + payload + "\nEOF\nfi\n")
        os.chmod(path, 0o755)
        return path

    def test_refresh_summarizes_and_records_changes(self):
        sys.path.insert(0, SERVER)
        import threading
        import prs
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh=self.make_gh(tmp))
            watcher.refresh()
            data = watcher.snapshot()
            self.assertEqual((data["login"], data["error"]), ("me", None))
            pr = data["prs"][0]
            self.assertEqual((pr["repo"], pr["unresolved"], pr["ci"]["state"], pr["ci"]["failed"][0]["name"]), ("o/r", 1, "FAILURE", "ci"))
            self.NODE["isDraft"] = False
            self.make_gh(tmp)
            watcher.refresh()
            texts = [c["text"] for c in watcher.snapshot()["prs"][0]["changes"]]
            self.assertIn("Ready for review になった", texts)
            self.assertTrue(os.path.exists(os.path.join(tmp, "prs.json")))

    def logging_gh(self, tmp, logfile):
        path = os.path.join(tmp, "gh")
        script = ("#!/bin/sh\necho \"$@\" >> " + logfile + "\n"
                  "if [ \"$2\" = user ]; then echo me; elif [ \"$1\" = pr ]; then :; "
                  "elif [ \"$1\" = api ] && [ \"$2\" != graphql ]; then echo '{\"allow_squash_merge\": true}'; "
                  "else cat " + os.path.join(tmp, "payload.json") + "; fi\n")
        open(path, "w").write(script)
        os.chmod(path, 0o755)
        return path

    def set_payload(self, tmp, node):
        open(os.path.join(tmp, "payload.json"), "w").write(json.dumps({"data": {"search": {"nodes": [node]}}}))

    def settle(self):
        import threading
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.daemon:
                t.join(timeout=5)

    def test_ai_review_and_actions(self):
        sys.path.insert(0, SERVER)
        import copy
        import threading
        import prs
        node = copy.deepcopy(self.NODE)
        node.update(recent={"nodes": []}, reviews={"nodes": []})
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            log = os.path.join(tmp, "calls")
            self.set_payload(tmp, node)
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh=self.logging_gh(tmp, log))
            watcher.refresh()
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["sha"], pr["ai"]["reviewed"], pr["ai"]["sent"], pr["self_reviewed"]), ("sha1", False, False, False))
            self.assertEqual(watcher.act("o/r", 7, "ready")[0], 200)
            self.assertEqual(watcher.act("o/r", 7, "merge")[0], 409)
            self.assertEqual(watcher.act("o/r", 99, "ai_review")[0], 404)
            self.assertEqual(watcher.act("o/r", 7, "ai_review")[0], 200)
            self.assertEqual(watcher.act("o/r", 7, "ai_review")[0], 409)
            self.assertEqual(watcher.act("o/r", 7, "self_review")[0], 200)
            calls = open(log).read()
            self.assertIn("pr comment 7 -R o/r -b @coderabbitai review", calls)
            self.assertIn("pr ready 7 -R o/r", calls)
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["ai"]["sent"], pr["ai"]["reviewed"], pr["self_reviewed"]), (True, False, True))
            self.settle()

            node["recent"] = {"nodes": [{"author": {"login": "coderabbitai"}, "createdAt": "2999-01-01T00:00:00Z", "body": "Review finished."}]}
            self.set_payload(tmp, node)
            watcher.refresh()
            self.assertTrue(watcher.snapshot()["prs"][0]["ai"]["reviewed"])
            node["headRefOid"] = "sha2"
            self.set_payload(tmp, node)
            watcher.refresh()
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["ai"]["sent"], pr["self_reviewed"]), (False, False))
            self.settle()

    def test_ai_review_by_check_or_review_on_head(self):
        sys.path.insert(0, SERVER)
        import prs
        node = dict(self.NODE, recent={"nodes": []}, reviews={"nodes": [{"author": {"login": "coderabbitai"}, "commit": {"oid": "sha1"}}]})
        self.assertTrue(prs.summarize(node)["_ai"]["on_head"])
        node = dict(node, reviews={"nodes": [{"author": {"login": "coderabbitai"}, "commit": {"oid": "old"}}]})
        self.assertFalse(prs.summarize(node)["_ai"]["on_head"])

    def test_missing_gh_is_reported_not_raised(self):
        sys.path.insert(0, SERVER)
        import threading
        import prs
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh="/nonexistent/gh")
            watcher.refresh()
            self.assertIn("nonexistent", watcher.snapshot()["error"])


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ide-tools-")
        self.work = os.path.join(self.tmp, "20260101_作業")
        os.makedirs(self.work)
        self.env = dict(os.environ, BDEV_QUEUE_ROOT=os.path.join(self.tmp, "q"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def request(self, body, *args):
        return subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(SERVER), "bin", "bdev-request"), *args], input=body.encode(), capture_output=True, env=self.env)

    def test_bdev_request_queues_once(self):
        r = self.request("echo hi\n", self.work)
        self.assertEqual(r.returncode, 0, r.stderr)
        pending = os.listdir(os.path.join(self.tmp, "q", "pending"))
        self.assertEqual(len(pending), 1)
        self.assertTrue(pending[0].endswith("-20260101_作業.sh"))
        self.assertIn("すでに", self.request("echo hi\n", self.work).stdout.decode())
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, "q", "pending"))), 1)

    def test_bdev_request_rejects_bad_input(self):
        self.assertNotEqual(self.request("echo hi\n", os.path.join(self.tmp, "none")).returncode, 0)
        self.assertNotEqual(self.request("  \n", self.work).returncode, 0)

    def test_run_and_report_writes_notice(self):
        script = os.path.join(SERVER, "run_and_report.sh")
        ok = subprocess.run([script, "-t", self.work, "echo", "done"], capture_output=True)
        self.assertEqual(ok.returncode, 0)
        bad = subprocess.run([script, "-t", self.work, "sh", "-c", "exit 3"], capture_output=True)
        self.assertEqual(bad.returncode, 3)
        comments = json.load(open(os.path.join(self.work, "comments.jsonc")))["comments"]
        self.assertEqual([c["status"] for c in comments], ["open", "open"])
        self.assertIn("完了", comments[0]["text"])
        self.assertIn("終了コードは 3", comments[1]["text"])


class CancelTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SERVER)
        import works
        self.works = works
        self.tmp = tempfile.mkdtemp(prefix="ide-cancel-")
        works.CFG.selection_since = "0"
        self.comments = [
            {"file": "index.html", "quote": "会話", "text": f"発言{i}", "status": "open", "created": f"2026-01-01T00:00:0{i}.000Z"}
            for i in range(1, 4)
        ]
        works.write_comments(self.tmp, self.comments)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pending_texts(self):
        return [c["text"] for c in self.works.pending_comments(self.tmp)]

    def test_cancel_queued_keeps_others_pending(self):
        self.assertTrue(self.works.cancel_queued(self.tmp, "2026-01-01T00:00:03.000Z"))
        self.assertEqual(self.pending_texts(), ["発言1", "発言2"])
        self.assertTrue(self.works.cancel_queued(self.tmp, "2026-01-01T00:00:01.000Z"))
        self.assertEqual(self.pending_texts(), ["発言2"])
        statuses = {c["text"]: c["status"] for c in self.works.read_comments(self.tmp)}
        self.assertEqual(statuses, {"発言1": "cancelled", "発言2": "open", "発言3": "cancelled"})

    def test_cancel_unknown_or_closed_is_noop(self):
        self.assertFalse(self.works.cancel_queued(self.tmp, "nothing"))
        self.works.cancel_queued(self.tmp, "2026-01-01T00:00:01.000Z")
        self.assertFalse(self.works.cancel_queued(self.tmp, "2026-01-01T00:00:01.000Z"))

    def test_answered_is_not_pending(self):
        self.works.set_status(self.tmp, {"2026-01-01T00:00:02.000Z"}, "answered")
        self.assertEqual(self.pending_texts(), ["発言1", "発言3"])

    def test_queued_excludes_processing(self):
        work = self.works.Work(self.tmp)
        work.processing = ["2026-01-01T00:00:01.000Z"]
        self.assertEqual(work.state()["queued"], ["2026-01-01T00:00:02.000Z", "2026-01-01T00:00:03.000Z"])
        self.assertEqual(work.state()["processing"], ["2026-01-01T00:00:01.000Z"])

    def test_reply_cli_marks_open_as_answered(self):
        cli = os.path.join(SERVER, "comments_cli.py")
        subprocess.run([sys.executable, "-I", cli, "reply", self.tmp, "index.html", "会話", "返信"], check=True)
        statuses = [c["status"] for c in self.works.read_comments(self.tmp)]
        self.assertEqual(statuses, ["answered", "answered", "answered", "done"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

class MigrateTest(unittest.TestCase):
    def test_old_open_with_later_reply_becomes_answered(self):
        sys.path.insert(0, SERVER)
        import migrate_status
        mk = lambda text, status, file="index.html", quote="会話", created="2026-12-01T00:00:00.000Z": {"file": file, "quote": quote, "text": text, "status": status, "created": created}
        comments = [mk("古い質問", "open"), mk("返信", "done"), mk("未返信", "open"), mk("選択", "open", "a.html", "q", "2026-01-01T00:00:00.000Z")]
        self.assertEqual(migrate_status.migrate(comments), 2)
        self.assertEqual([c["status"] for c in comments], ["answered", "done", "open", "answered"])

