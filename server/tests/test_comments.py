import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import works  # noqa: E402

CLI = str(Path(__file__).resolve().parent.parent / "comments_cli.py")


class BrokenComments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.path = self.folder / "comments.jsonc"

    def tearDown(self):
        self.tmp.cleanup()

    def add(self):
        works.append_comment(str(self.folder), {"file": "index.html", "quote": "会話", "text": "新", "status": "open"})

    def texts(self):
        return [c["text"] for c in json.loads(self.path.read_text(encoding="utf-8"))["comments"]]

    def backups(self):
        return [p.read_bytes() for p in self.folder.glob("comments.jsonc.broken-*")]

    def test_broken_file_is_kept_aside_before_writing(self):
        for body in (b'{"comments": [{"text": "\xe5\x8f\xa4"', b'{"other": []}', b"[]", b"\xff"):
            with self.subTest(body=body):
                for p in self.folder.glob("comments.jsonc*"):
                    p.unlink()
                self.path.write_bytes(body)
                self.add()
                self.assertEqual(self.backups(), [body])
                self.assertEqual(self.texts(), ["新"])

    def test_missing_or_empty_file_makes_no_backup(self):
        self.add()
        self.path.write_text("", encoding="utf-8")
        self.add()
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.texts(), ["新"])


class CreatedIsUnique(unittest.TestCase):
    """created はコメントを指す ID なので、同じ値があると、まとめて返信済みになる。"""

    def test_cli_entries_in_a_row_get_different_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            for i in range(5):
                subprocess.run([sys.executable, "-I", CLI, "notice", folder, f"通知{i}"], check=True)
                subprocess.run([sys.executable, "-I", CLI, "reply", folder, "other.html", "q", f"返信{i}"], check=True)
            comments = works.read_comments(folder)
            created = [c["created"] for c in comments]
            self.assertEqual(len(set(created)), 10, created)
            works.set_status(folder, {created[0]}, "answered")
            self.assertEqual([c["text"] for c in works.pending_comments(folder)], [f"通知{i}" for i in range(1, 5)])


if __name__ == "__main__":
    unittest.main()
