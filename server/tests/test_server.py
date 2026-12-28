import http.client, urllib.parse, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
TOKEN = "k" * 40


class Server:
    def __init__(self, root, port, token_file, audit, qroot=None, extra=()):
        cmd = [sys.executable, "-I", f"{SERVER}/main.py", "--port", str(port), "--work-root", root, "--cwd", root,
               "--token-file", token_file, "--audit", audit, "--claude", f"{sys.executable} {HERE}/fake_claude.py",
               "--queue-root", qroot or os.path.join(os.path.dirname(root), "queue"), "--notify", f"{HERE}/fake_notify.sh", "--prs-interval", "0", "--state-dir", os.path.join(os.path.dirname(root), "state"),
               "--web-dir", os.path.join(os.path.dirname(root), "shared"), *extra]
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

    def test_04b_loader_injected(self):
        d = os.path.join(self.root, self.work, "hand")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "a.html"), "w") as f:
            f.write("<html><body><p>x</p></body></html>")
        s, body = self.srv.req("GET", f"/_work/{self.work}/hand/a.html", host="artifacts")
        self.assertEqual(s, 200)
        self.assertEqual(body.count(b"/_work/comments.js"), 1)
        self.assertLess(body.index(b"comments.js"), body.index(b"</body>"))

    def test_05_comment_gets_reply(self):
        s, r = self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "hello"}, host="artifacts")
        self.assertEqual(s, 200)
        last = wait(lambda: next((c for c in reversed(self.comments()) if c["status"] == "done"), None))
        self.assertIsNotNone(last)
        self.assertEqual(last["text"], "echo: hello")
        prompt = next(c for c in self.comments() if c["text"] == "hello")
        self.assertEqual(last["to"], prompt["created"])
        listing = self.srv.req("GET", "/api/works")[1]["items"]
        self.assertEqual(listing[0]["title"], "試験の作業")
        row = next(i for i in self.srv.req("GET", "/api/overview?light=1")[1]["items"] if i["name"] == self.work)
        self.assertEqual(row["last_reply"], last["created"])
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
        prompt = next(c for c in self.comments()[before:] if c["text"] == "SLEEP")
        self.assertEqual(done["to"], prompt["created"])

    def progress(self, host="app"):
        return self.srv.req("GET", f"/api/works/{self.work}", host=host)[1]["state"]["progress"]

    def test_06c_progress_is_shown_while_working_and_cleared_after(self):
        before = len(self.comments())
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "STEPS"})
        shown = wait(lambda: self.progress() if len(self.progress()) >= 4 else None)
        self.assertEqual(shown[:2], [{"kind": "text", "text": "設定を読みます"}, {"kind": "tool", "text": "Read", "title": "設定ファイルを読む /x/a.py", "detail": "/x/a.py"}])
        self.assertEqual(self.progress(host="artifacts"), [])
        self.assertTrue(wait(lambda: any(c["text"] == "echo: STEPS" for c in self.comments()[before:]), 10))
        self.assertEqual(self.progress(), [])
        self.assertNotIn("Read /x/a.py", json.dumps(self.comments()[before:], ensure_ascii=False))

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
        self.assertGreater(self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]["since"], 0)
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

    def test_06d_send_now_joins_the_running_turn_in_the_same_thread(self):
        post = lambda text, **extra: self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": text, **extra})[1]["created"]
        state = lambda: self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]
        send = lambda created: self.srv.req("POST", f"/api/works/{self.work}/send-now", {"created": created})
        s, r = send("nope")
        self.assertEqual((s, r["ok"], r["result"]), (409, False, "unavailable"))
        slow = post("SLEEP")
        self.assertTrue(wait(lambda: slow in state()["processing"] and state()["inject_thread"]))
        self.assertEqual(state()["inject_thread"], ["index.html", "会話"])
        other = post("other", file="index.html", quote="別の箇所")
        s, r = send(other)
        self.assertEqual((s, r["ok"], r["result"]), (409, False, "other_thread"))
        s, r = send("nope")
        self.assertEqual((s, r["ok"], r["result"]), (409, False, "none"))
        joined = post("joined")
        s, r = send(joined)
        self.assertEqual((s, r["result"]), (200, "sent"))
        self.assertIn(joined, state()["processing"])
        self.assertEqual(send(joined)[1]["result"], "none")
        self.assertTrue(wait(lambda: {c["text"]: c["status"] for c in self.comments()}.get("joined") == "answered"))
        by_text = {c["text"]: c["status"] for c in self.comments() if c["text"] in ("SLEEP", "joined")}
        self.assertEqual(by_text, {"SLEEP": "answered", "joined": "answered"})
        self.assertEqual(sum(1 for c in self.comments() if c.get("text") == "echo: SLEEP + joined"), 1)
        by_created = {c["text"]: c for c in self.comments() if c["text"] in ("SLEEP", "joined")}
        answer = next(c for c in self.comments() if c.get("text") == "echo: SLEEP + joined")
        self.assertEqual(answer["to"], by_created["joined"]["created"])
        self.assertTrue(wait(lambda: state()["inject_thread"] is None))
        self.assertTrue(wait(lambda: any(c["text"].startswith("echo: [") and c["text"].endswith("other") for c in self.comments())))

    def test_06f_interrupt_also_closes_the_comment_sent_into_the_turn(self):
        post = lambda text: self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": text})[1]["created"]
        state = lambda: self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]
        slow = post("SLEEPHOLD")
        self.assertTrue(wait(lambda: slow in state()["processing"] and state()["inject_thread"]))
        extra = post("extra")
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/send-now", {"created": extra})[1]["result"], "sent")
        self.assertEqual(self.srv.req("POST", f"/api/works/{self.work}/interrupt", {})[1]["result"], "interrupting")
        statuses = lambda: {c["text"]: c["status"] for c in self.comments() if c["text"] in ("SLEEPHOLD", "extra")}
        self.assertTrue(wait(lambda: statuses() == {"SLEEPHOLD": "cancelled", "extra": "cancelled"}))
        time.sleep(1)
        self.assertFalse(any(c.get("text") == "echo: extra" for c in self.comments()))

    def test_06e_turn_started_by_claude_itself_shows_as_working(self):
        state = lambda: self.srv.req("GET", f"/api/works/{self.work}")[1]["state"]
        self.srv.req("POST", f"/api/works/{self.work}/comments", {"text": "AUTOTURN"})
        self.assertTrue(wait(lambda: any(c["text"] == "echo: AUTOTURN" for c in self.comments())))
        self.assertTrue(wait(lambda: state()["working"] and state()["since"] > 0 and not state()["processing"], 5))
        self.assertTrue(wait(lambda: any(c["text"] == "続きが終わりました" for c in self.comments()), 6))
        self.assertTrue(wait(lambda: not state()["working"]))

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


class AllowHostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="host-test-")
        token_file = os.path.join(cls.tmp, "token")
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        cls.root, cls.work = make_root(cls.tmp)
        cls.srv = Server(cls.root, 18790, token_file, os.path.join(cls.tmp, "audit.log"), extra=("--allow-host", "phone.example"))

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, method, path, host, origin=None, port=18790):
        h = {"Host": host, "Cookie": f"bdev_token={TOKEN}", "Content-Type": "application/json"}
        if origin:
            h["Origin"] = origin
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(method, path, body=json.dumps({"text": "x"}) if method == "POST" else None, headers=h)
        return c.getresponse().status

    def test_allowed_name_is_accepted_and_unknown_is_not(self):
        self.assertEqual(self.call("GET", "/api/works", "phone.example:18790"), 200)
        self.assertEqual(self.call("GET", "/api/works", "127.0.0.1:18790"), 200)
        self.assertEqual(self.call("GET", "/api/works", "evil.example:18790"), 403)
        self.assertEqual(self.call("GET", "/_work/comments.js", "phone.example:18791", port=18791), 200)
        self.assertEqual(self.call("GET", "/_work/comments.js", "evil.example:18791", port=18791), 403)
        self.assertEqual(self.call("GET", "/api/works", "phone.example:9999"), 403)

    def test_malformed_allow_host_is_refused_at_startup(self):
        r = subprocess.run([sys.executable, "-I", f"{SERVER}/main.py", "--work-root", self.tmp, "--allow-host", "bad host:80"], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--allow-host", r.stderr)

    def test_origin_must_match_the_host_that_was_used(self):
        path = f"/api/works/{self.work}/comments"
        self.assertEqual(self.call("POST", path, "phone.example:18790", origin="http://phone.example:18790"), 200)
        self.assertEqual(self.call("POST", path, "phone.example:18790", origin="http://127.0.0.1:18790"), 403)
        self.assertEqual(self.call("POST", path, "phone.example:18790", origin="http://evil.example:18790"), 403)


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

    def test_pr_api_per_work(self):
        task = "20260101_0002_x_prlist"
        os.makedirs(os.path.join(self.root, task), exist_ok=True)
        open(os.path.join(self.root, task, "work.jsonc"), "w").write('{"title": "a", "repo": "x", "summary": "s"}')
        self.srv.req("POST", f"/api/works/{task}/timeline", {"ops": [{"op": "add", "kind": "pr", "title": "r #1", "pr": "https://github.com/o/r/pull/1"}]}, host="artifacts")
        c = http.client.HTTPConnection("127.0.0.1", 18774)
        c.request("GET", f"/api/works/{task}/prs", headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); data = json.loads(r.read())
        self.assertEqual(r.status, 200)
        self.assertEqual(data["scope"]["task"], task)
        self.assertEqual([(p["number"], p["stub"]) for p in data["prs"]], [(1, True)])
        c.request("GET", "/api/works/nothing/prs", headers={"Host": "127.0.0.1:18774", "Cookie": f"bdev_token={TOKEN}"})
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 404)

    def test_pr_add_watch_act(self):
        task = "20260101_0003_x_pract"
        os.makedirs(os.path.join(self.root, task), exist_ok=True)
        open(os.path.join(self.root, task, "work.jsonc"), "w").write('{"title": "a", "repo": "x", "summary": "s"}')
        base = f"/api/works/{task}/prs"
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://example.com/x"}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("POST", base + "/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("POST", f"/api/works/{task}/timeline", {"ops": [{"op": "add", "kind": "pr", "title": "r #7", "pr": "https://github.com/o/r/pull/7"}]}, host="artifacts")[0], 200)
        s, data = self.srv.req("GET", base, host="artifacts")
        self.assertEqual([p["number"] for p in data["prs"] if p["number"] == 7], [7])
        self.assertEqual(self.srv.req("POST", base + "/watch", {"repo": "o/r", "number": 7, "on": True}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/watch", {"repo": "o/r", "number": "7", "on": True}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/act", {"repo": "o/r", "number": 7, "action": "nuke"}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/act", {"repo": "o/r", "number": 7, "action": "merge"}, host="artifacts")[0], 404)
        self.assertEqual(self.srv.req("GET", base + "/candidates", host="artifacts")[0], 200)
        self.assertEqual(self.srv.req("POST", "/api/works/nothing/prs/add", {"url": "https://github.com/o/r/pull/7"}, host="artifacts")[0], 404)

    def test_archive_and_restore(self):
        task = "20260101_0001_x_archive"
        folder = os.path.join(self.root, task)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "work.jsonc"), "w").write('{"title": "a", "repo": "x", "summary": "s"}')
        open(os.path.join(folder, "memo.html"), "w").write("<title>メモ</title>")
        base = f"/api/works/{task}"
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["../x.html"]}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["index.html"]}, host="artifacts")[0], 400)
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["nothing.html"]}, host="artifacts")[0], 404)
        self.srv.req("POST", base + "/timeline", {"ops": [{"op": "add", "title": "x", "files": ["memo.html"]}]}, host="artifacts")
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["memo.html"]}, host="artifacts")[0], 409)
        s, doc = self.srv.req("GET", base + "/timeline", host="artifacts")
        self.srv.req("POST", base + "/timeline", {"ops": [{"op": "set", "id": doc["items"][0]["id"], "fields": {"files": [], "kind": "pr", "evidence": {"self": ["memo.html"]}}}]}, host="artifacts")
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["memo.html"]}, host="artifacts")[0], 409)
        s, doc = self.srv.req("GET", base + "/timeline", host="artifacts")
        self.srv.req("POST", base + "/timeline", {"ops": [{"op": "set", "id": doc["items"][0]["id"], "fields": {"files": [], "evidence": {"self": []}}}]}, host="artifacts")
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["memo.html"]}, host="artifacts")[0], 200)
        self.assertTrue(os.path.exists(os.path.join(folder, ".archive", "memo.html")))
        s, detail = self.srv.req("GET", base, host="artifacts")
        self.assertEqual(([h["name"] for h in detail["html"]], [a["name"] for a in detail["archived"]]), ([], ["memo.html"]))
        self.assertEqual(self.srv.req("POST", base + "/archive", {"names": ["memo.html"], "restore": True}, host="artifacts")[0], 200)
        self.assertTrue(os.path.exists(os.path.join(folder, "memo.html")))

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

    def test_new_work_creates_folder_with_work_jsonc(self):
        s, r = self.srv.req("POST", "/api/works/new", {"title": "PR 1180 のレビュー/確認", "repo": "my_repo"})
        self.assertEqual(s, 200)
        self.assertRegex(r["name"], r"^\d{8}_\d{4}_PR1180のレビュー確認$")
        meta = open(os.path.join(self.root, r["name"], "work.jsonc"), encoding="utf-8").read()
        self.assertIn("PR1180のレビュー確認", meta)
        s2, r2 = self.srv.req("POST", "/api/works/new", {"title": "PR 1180 のレビュー/確認", "repo": "my_repo"})
        self.assertEqual(s2, 200)
        self.assertNotEqual(r["name"], r2["name"])
        self.assertEqual(self.srv.req("POST", "/api/works/new", {"title": "  ", "repo": ""})[0], 400)
        self.assertEqual(self.srv.req("POST", "/api/works/new", {"title": "x"}, host="artifacts")[0], 403)

    def test_title_can_be_renamed_keeping_other_keys(self):
        _, r = self.srv.req("POST", "/api/works/new", {"title": "旧題名"})
        self.assertRegex(r["name"], r"^\d{8}_\d{4}_旧題名$")
        url = "/api/works/" + urllib.parse.quote(r["name"]) + "/title"
        s, res = self.srv.req("POST", url, {"title": "  新しい 題名  "})
        self.assertEqual((s, res["title"]), (200, "新しい 題名"))
        meta = open(os.path.join(self.root, r["name"], "work.jsonc"), encoding="utf-8").read()
        self.assertIn("新しい 題名", meta)
        self.assertIn('"repo": "misc"', meta)
        self.assertEqual(self.srv.req("POST", url, {"title": " "})[0], 400)
        self.assertEqual(self.srv.req("POST", url, {"title": "x"}, host="artifacts")[0], 403)

    def test_reviewers_are_saved_per_work_and_cleaned(self):
        _, r = self.srv.req("POST", "/api/works/new", {"title": "レビュアー確認"})
        url = "/api/works/" + urllib.parse.quote(r["name"]) + "/reviewers"
        self.assertEqual(self.srv.req("GET", url)[1], {"reviewers": [], "candidates": []})
        s, res = self.srv.req("POST", url, {"reviewers": ["daisuke-3", "daisuke-3", "bad name", "x;rm", "ega130"]}, host="artifacts")
        self.assertEqual((s, res["reviewers"]), (200, ["daisuke-3", "ega130"]))
        self.assertEqual(self.srv.req("GET", url, host="artifacts")[1]["reviewers"], ["daisuke-3", "ega130"])
        meta = open(os.path.join(self.root, r["name"], "work.jsonc"), encoding="utf-8").read()
        self.assertIn('"title": "レビュアー確認"', meta)
        self.assertEqual(self.srv.req("POST", url, {"reviewers": "a"})[0], 400)

    def test_reviewer_candidates_are_not_cut_to_the_saved_limit(self):
        sys.path.insert(0, SERVER)
        import works
        with tempfile.TemporaryDirectory(prefix="ide-rv-") as tmp:
            path = os.path.join(tmp, "settings.json")
            open(path, "w").write(json.dumps({"reviewers": [f"user{i}" for i in range(38)]}))
            self.assertEqual(len(works.candidate_reviewers(path)), 38)
            self.assertEqual(works.candidate_reviewers(os.path.join(tmp, "none.json")), [])

    def test_new_work_starts_from_the_template_in_settings(self):
        sys.path.insert(0, SERVER)
        import timeline
        import works
        with tempfile.TemporaryDirectory(prefix="ide-tpl-") as tmp:
            path = os.path.join(tmp, "settings.json")
            open(path, "w").write(json.dumps({"template": [
                {"title": "計画", "owner": "ai", "evil": "x"},
                {"title": "フェーズ 1 の実装", "kind": "pr", "group": "フェーズ 1"},
                {"title": "フェーズ 1 の QA", "owner": "human", "group": "フェーズ 1"},
                {"no_title": True},
            ]}))
            template = works.read_template(path)
            self.assertEqual([t["title"] for t in template], ["計画", "フェーズ 1 の実装", "フェーズ 1 の QA"])
            self.assertNotIn("evil", template[0])
            before = works.CFG.work_root
            works.CFG.work_root = tmp
            try:
                name = works.create_work("ひな形確認", "misc", template)
            finally:
                works.CFG.work_root = before
            items = timeline.load(os.path.join(tmp, name))["items"]
            self.assertEqual([(i["title"], i["kind"], i["group"], i["owner"]) for i in items], [("計画", "step", "", "ai"), ("フェーズ 1 の実装", "pr", "フェーズ 1", "ai"), ("フェーズ 1 の QA", "step", "フェーズ 1", "human")])
            self.assertEqual(works.read_template(os.path.join(tmp, "none.json")), [])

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
        self.assertEqual(self.srv.req("GET", "/api/pty/shells")[1]["items"], [r["session"]])
        self.assertEqual(self.srv.req("GET", "/api/pty/shells", host="artifacts")[0], 403)
        self.assertEqual(s, 200)
        sid = r["session"]
        busy = lambda: self.srv.req("GET", f"/api/pty/{sid}/busy")[1]["busy"]
        self.assertTrue(wait(lambda: not busy()))
        self.assertEqual(self.srv.req("GET", f"/api/pty/{sid}/busy", host="artifacts")[0], 403)
        self.srv.req("POST", f"/api/pty/{sid}/input", {"data": "sleep 3\n"})
        self.assertTrue(wait(busy))
        self.assertTrue(wait(lambda: not busy()))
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
    def test_root_index_points_to_app(self):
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

    def test_refresh_does_not_hang_when_a_pr_disappears(self):
        sys.path.insert(0, SERVER)
        import copy
        import threading
        import prs
        node = copy.deepcopy(self.NODE)
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            log = os.path.join(tmp, "calls")
            self.set_payload(tmp, node)
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh=self.logging_gh(tmp, log))
            watcher.refresh()
            open(os.path.join(tmp, "payload.json"), "w").write(json.dumps({"data": {"search": {"nodes": []}}}))
            worker = threading.Thread(target=watcher.refresh, daemon=True)
            worker.start()
            worker.join(timeout=10)
            self.assertFalse(worker.is_alive())
            self.assertEqual(watcher.snapshot()["prs"], [])
            self.settle()

    def test_ai_review_and_actions(self):
        sys.path.insert(0, SERVER)
        import copy
        import threading
        import prs
        node = copy.deepcopy(self.NODE)
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            log = os.path.join(tmp, "calls")
            self.set_payload(tmp, node)
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh=self.logging_gh(tmp, log))
            watcher.refresh()
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["sha"], pr["ai"]["reviewed"], pr["ai"]["sent"], pr["self_reviewed"]), ("sha1", False, False, False))
            self.assertEqual(watcher.act("o/r", 7, "ready", ["daisuke-3", "me", "ega130"])[0], 200)
            self.assertEqual(watcher.act("o/r", 7, "merge")[0], 409)
            self.assertEqual(watcher.act("o/r", 99, "ai_review")[0], 404)
            self.assertEqual(watcher.act("o/r", 7, "ai_review")[0], 200)
            self.assertEqual(watcher.act("o/r", 7, "ai_review")[0], 409)
            self.assertEqual(watcher.act("o/r", 7, "self_review")[0], 200)
            calls = open(log).read()
            self.assertIn("pr comment 7 -R o/r -b @coderabbitai review", calls)
            self.assertIn("pr ready 7 -R o/r", calls)
            self.assertIn("pr edit 7 -R o/r --add-reviewer daisuke-3,ega130", calls)
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["ai"]["sent"], pr["ai"]["reviewed"], pr["self_reviewed"]), (True, False, True))
            self.settle()

            node["commits"] = {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {"nodes": [{"__typename": "CheckRun", "name": "CodeRabbit", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "", "startedAt": "2026-12-10T00:00:00Z", "completedAt": "2026-12-10T00:01:00Z"}]}}}}]}
            self.set_payload(tmp, node)
            watcher.refresh()
            self.assertTrue(watcher.snapshot()["prs"][0]["ai"]["reviewed"])
            node["headRefOid"] = "sha2"
            self.set_payload(tmp, node)
            watcher.refresh()
            pr = watcher.snapshot()["prs"][0]
            self.assertEqual((pr["ai"]["sent"], pr["self_reviewed"]), (False, False))
            self.settle()

    def test_ai_review_is_done_when_coderabbit_says_already_reviewed(self):
        import prs
        node = dict(self.NODE, headRefOid="sha1", recent={"nodes": [{"author": {"login": "coderabbitai"}, "createdAt": "2026-12-11T09:32:00Z", "body": "Already reviewed the last commit."}]}, reviews={"nodes": []})
        sent = {"sha": "sha1", "at": "2026-12-11T09:31:39Z"}
        p = prs.summarize(node)
        prs.attach_actions([p], {prs.key_of(p): {"ai_review": sent}})
        self.assertTrue(p["ai"]["reviewed"])
        q = prs.summarize(dict(node, reviews={"nodes": [{"author": {"login": "coderabbitai"}, "commit": {"oid": "sha1"}}]}, recent={"nodes": []}))
        prs.attach_actions([q], {})
        self.assertTrue(q["ai"]["reviewed"])
        n = prs.summarize(dict(node, recent={"nodes": [{"author": {"login": "coderabbitai"}, "createdAt": "2026-12-11T09:32:00Z", "body": "No files to review."}]}))
        prs.attach_actions([n], {prs.key_of(n): {"ai_review": sent}})
        self.assertTrue(n["ai"]["reviewed"])
        r = prs.summarize(dict(node, recent={"nodes": []}))
        prs.attach_actions([r], {prs.key_of(r): {"ai_review": sent}})
        self.assertEqual((r["ai"]["reviewed"], r["ai"]["sent"]), (False, True))

    def test_ai_review_is_done_when_a_request_after_the_push_was_answered(self):
        import prs
        said = lambda login, at, body: {"author": {"login": login}, "createdAt": at, "body": body}
        def summarize(recent, committed="2026-12-11T09:00:00Z"):
            node = dict(self.NODE, headRefOid="sha1", recent={"nodes": recent}, reviews={"nodes": []})
            node["commits"] = {"nodes": [{"commit": dict(node["commits"]["nodes"][0]["commit"], committedDate=committed)}]}
            p = prs.summarize(node)
            prs.attach_actions([p], {})
            return p["ai"]["reviewed"]
        asked = said("someone", "2026-12-11T09:30:00Z", "@coderabbitai review")
        answered = said("coderabbitai", "2026-12-11T09:31:00Z", "No files to review.")
        self.assertTrue(summarize([asked, answered]))
        self.assertFalse(summarize([answered]))
        self.assertFalse(summarize([asked]))
        self.assertFalse(summarize([said("someone", "2026-12-11T08:00:00Z", "@coderabbitai review"), said("coderabbitai", "2026-12-11T08:01:00Z", "No files to review.")]))
        self.assertFalse(summarize([asked, answered], committed=""))
        self.assertFalse(summarize([said("coderabbitai", "2026-12-11T09:30:00Z", "No files to review. @coderabbitai review で再開できます")]))
        self.assertFalse(summarize([said("coderabbitai", "2026-12-11T09:10:00Z", "No files to review."), asked]))

    def test_ai_review_is_read_from_the_check(self):
        sys.path.insert(0, SERVER)
        import prs
        roll = lambda status, conclusion: {"state": "SUCCESS", "contexts": {"nodes": [{"__typename": "CheckRun", "name": "CodeRabbit", "status": status, "conclusion": conclusion}]}}
        self.assertEqual(prs.ai_check(roll("COMPLETED", "SUCCESS")), "SUCCESS")
        self.assertEqual(prs.ai_check(roll("IN_PROGRESS", None)), "RUNNING")
        self.assertEqual(prs.ai_check(roll("COMPLETED", "FAILURE")), "FAILED")
        self.assertEqual(prs.ai_check(None), "")

    def test_missing_gh_is_reported_not_raised(self):
        sys.path.insert(0, SERVER)
        import threading
        import prs
        with tempfile.TemporaryDirectory(prefix="ide-prs-") as tmp:
            watcher = prs.Watcher(os.path.join(tmp, "prs.json"), threading.Event(), gh="/nonexistent/gh")
            watcher.refresh()
            self.assertIn("nonexistent", watcher.snapshot()["error"])


class ProgressEntriesTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SERVER)
        import works
        self.entries = works.progress_entries

    def test_text_and_tool_use_are_kept_apart(self):
        got = self.entries([{"type": "text", "text": "読みます"}, {"type": "tool_use", "name": "Read", "input": {"file_path": "/x/a.py"}}])
        self.assertEqual(got, [{"kind": "text", "text": "読みます"}, {"kind": "tool", "text": "Read", "title": "", "detail": "/x/a.py"}])

    def test_tool_description_becomes_the_title_and_the_command_stays_as_detail(self):
        got = self.entries([{"type": "tool_use", "name": "Bash", "input": {"description": "先頭 3 件を見る", "command": "ls | head -3"}}])
        self.assertEqual(got, [{"kind": "tool", "text": "Bash", "title": "先頭 3 件を見る", "detail": "ls | head -3"}])

    def test_long_text_is_clipped_and_keeps_line_breaks(self):
        got = self.entries([{"type": "text", "text": "a\n" + "あ" * 3000}])
        self.assertEqual(len(got[0]["text"]), 1000)
        self.assertIn("\n", got[0]["text"])

    def test_empty_thinking_is_skipped(self):
        self.assertEqual(self.entries([{"type": "text", "text": "前置き"}, {"type": "thinking", "thinking": ""}]), [{"kind": "text", "text": "前置き"}])

    def test_nothing_to_show(self):
        self.assertEqual(self.entries([]), [])
        self.assertEqual(self.entries(None), [])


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
