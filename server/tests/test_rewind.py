import json
import os
import shutil
import tempfile
import unittest

from test_server import TOKEN, Server, make_root, wait


class RewindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rewind-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        token = os.path.join(self.tmp, "token")
        fd = os.open(token, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        self.root, self.work = make_root(self.tmp)
        saved = {k: os.environ.get(k) for k in ("HOME", "FAKE_TRANSCRIPT")}
        os.environ.update(HOME=self.tmp, FAKE_TRANSCRIPT="1")
        try:
            self.srv = Server(self.root, 18830, token, os.path.join(self.tmp, "audit.log"))
        finally:
            for key, value in saved.items():
                os.environ.pop(key) if value is None else os.environ.update({key: value})
        self.addCleanup(self.srv.stop)
        self.url = f"/api/works/{self.work}"

    def comments(self):
        return self.srv.req("GET", f"{self.url}/comments")[1]["comments"]

    def say(self, text):
        self.srv.req("POST", f"{self.url}/comments", {"text": text})
        self.assertTrue(wait(lambda: any(c["text"] == f"echo: {text}" for c in self.comments())))
        self.assertTrue(wait(lambda: not self.srv.req("GET", self.url)[1]["state"]["working"]))

    def of(self, text):
        return next(c for c in self.comments() if c["text"] == text)

    def rewind(self, text, files=False, host="app"):
        return self.srv.req("POST", f"{self.url}/rewind", {"created": self.of(text)["created"], "files": files}, host=host)

    def launches(self):
        with open(os.path.join(self.tmp, "argv.log")) as f:
            return [json.loads(line) for line in f]

    def session(self):
        with open(os.path.join(self.root, self.work, ".session")) as f:
            return f.read().strip()

    def test_rewind_hides_later_messages_and_resumes_from_there(self):
        for text in ("one", "two", "three"):
            self.say(text)
        self.assertTrue(self.of("two")["rewindable"])
        self.assertNotIn("rewind", self.of("two"))
        self.assertEqual(self.rewind("two", host="artifacts")[0], 403)
        status, body = self.rewind("two", files=True)
        self.assertEqual((status, body["text"]), (200, "two"))
        self.assertTrue(self.of("two")["rewound"] and self.of("echo: three")["rewound"])
        self.assertNotIn("rewound", self.of("echo: one"))
        files = self.launches()[-1]
        self.assertIn("--rewind-files", files["argv"])
        self.assertEqual(files["checkpoint"], "true")
        self.say("again")
        self.assertIn("--resume-session-at", self.launches()[-1]["argv"])
        with open(os.path.join(self.root, self.work, ".rewind.json")) as f:
            self.assertIsNone(json.load(f)["resume_at"])

    def test_first_message_starts_a_new_conversation(self):
        self.say("one")
        before = self.session()
        self.assertEqual(self.rewind("one")[0], 200)
        self.assertNotEqual(self.session(), before)
        self.say("fresh")
        self.assertIn("--session-id", self.launches()[-1]["argv"])

    def test_messages_before_compaction_cannot_be_rewound(self):
        self.say("one")
        self.say("COMPACT")
        self.say("after")
        self.assertNotIn("rewindable", self.of("one"))
        self.assertNotIn("rewindable", self.of("COMPACT"))
        self.assertTrue(self.of("after")["rewindable"])
        self.assertEqual(self.rewind("one")[0], 409)

    def test_failed_file_restore_keeps_the_conversation(self):
        self.say("one")
        self.say("two")
        open(os.path.join(self.tmp, "rewind-fails"), "w").close()
        self.assertEqual(self.rewind("two", files=True)[0], 409)
        self.assertNotIn("rewound", self.of("two"))
