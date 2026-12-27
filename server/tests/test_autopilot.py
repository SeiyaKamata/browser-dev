import os
import shutil
import tempfile
import time
import unittest

from test_server import TOKEN, Server, make_root, wait


class AutopilotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="autopilot-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        token = os.path.join(tmp, "token")
        fd = os.open(token, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        root, work = make_root(tmp)
        self.pending, self.work = os.path.join(tmp, "queue", "pending"), work
        self.srv = Server(root, 18830, token, os.path.join(tmp, "audit.log"))
        self.addCleanup(self.srv.stop)
        self.url = f"/api/works/{work}"

    def comments(self):
        return self.srv.req("GET", f"{self.url}/comments")[1]["comments"]

    def state(self):
        return self.srv.req("GET", f"{self.url}/autopilot")[1]

    def start(self, goal, limit=2):
        return self.srv.req("POST", f"{self.url}/autopilot", {"action": "start", "goal": goal, "done_when": "", "limit": limit})

    def stopped(self):
        self.assertTrue(wait(lambda: not self.state()["on"], 40))
        return [c["text"] for c in self.comments() if c.get("by") and c["status"] == "done"][-1]

    def sent(self):
        return [c for c in self.comments() if c.get("by") and c["status"] != "done"]

    def test_director_and_worker_talk_until_the_limit(self):
        self.assertEqual(self.start("育てる")[0], 200)
        self.assertIn("回数の上限 2 回", self.stopped())
        self.assertEqual([c["status"] for c in self.sent()], ["answered", "answered"])
        self.assertEqual(sum(c["text"] == "echo: 次の指示" for c in self.comments()), 2)

    def test_director_can_finish_or_ask_for_a_person(self):
        self.start("FINISH")
        self.assertIn("達成したと判断しました", self.stopped())
        self.start("ASKME")
        self.assertTrue(wait(lambda: any("判断が必要です" in c["text"] for c in self.comments()), 40))
        self.assertEqual(self.sent(), [])

    def test_waits_for_a_person_to_answer_a_permission(self):
        self.srv.req("POST", f"{self.url}/comments", {"text": "PERM"})
        self.assertTrue(wait(lambda: self.srv.req("GET", self.url)[1]["state"]["permissions"], 20))
        self.start("育てる", limit=1)
        time.sleep(2)
        self.assertEqual(self.sent(), [])
        self.assertFalse(self.state()["thinking"])

    def test_waits_while_a_command_request_is_pending(self):
        os.makedirs(self.pending, exist_ok=True)
        request = os.path.join(self.pending, f"20260101000000-{self.work}.sh")
        with open(request, "w") as f:
            f.write("true\n")
        self.start("育てる", limit=1)
        time.sleep(7)
        self.assertEqual(self.sent(), [])
        os.unlink(request)
        self.assertTrue(wait(self.sent, 20))

    def test_stop_while_thinking_sends_nothing(self):
        self.start("SLOW")
        self.assertTrue(wait(lambda: self.state()["thinking"], 40))
        self.srv.req("POST", f"{self.url}/autopilot", {"action": "stop"})
        self.assertIn("停止ボタン", self.stopped())
        time.sleep(4)
        self.assertEqual(self.sent(), [])

    def test_artifact_pages_cannot_use_it_and_bad_input_is_refused(self):
        self.assertEqual(self.srv.req("POST", f"{self.url}/autopilot", {"action": "start", "goal": "x", "limit": 1}, host="artifacts")[0], 403)
        self.assertEqual(self.srv.req("GET", f"{self.url}/autopilot", host="artifacts")[0], 403)
        self.assertEqual(self.start("x", limit=0)[0], 400)
        self.assertEqual(self.start(" ")[0], 400)
        self.assertFalse(self.state()["on"])
