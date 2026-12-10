import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prs  # noqa: E402


def make(root, name, body):
    folder = Path(root) / name
    folder.mkdir()
    (folder / ".prs.jsonc").write_text(body, encoding="utf-8")


class TaskLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        make(root, "a", '// メモ\n{"prs": [{"url": "https://github.com/o/r/pull/1", "repo": "o/r", "number": 1}]}\n')
        make(root, "b", '{"prs": [{"url": "https://github.com/o/r/pull/2"}, {"url": "https://github.com/o/r/pull/1"}]}\n')
        make(root, "c", "壊れた中身")
        self.data = {"prs": [{"repo": "o/r", "number": n} for n in (1, 2, 3)]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_prs_get_their_tasks(self):
        out = prs.with_tasks(self.data, self.tmp.name)
        self.assertEqual([p["tasks"] for p in out["prs"]], [["a", "b"], ["b"], []])
        self.assertNotIn("scope", out)

    def test_task_filter_keeps_only_its_prs(self):
        out = prs.with_tasks(self.data, self.tmp.name, "b")
        self.assertEqual([p["number"] for p in out["prs"]], [1, 2])
        self.assertEqual(out["scope"], {"task": "b", "total": 3})

    def test_unknown_task_is_empty(self):
        self.assertEqual(prs.with_tasks(self.data, self.tmp.name, "zzz")["prs"], [])


if __name__ == "__main__":
    unittest.main()


class WatchMessages(unittest.TestCase):
    def pr(self, changes):
        return {"repo": "o/r", "number": 1, "changes": changes}

    def test_new_changes_notify_every_task(self):
        out, gone = prs.watch_messages([self.pr([{"epoch": 100, "text": "CI が失敗になった"}, {"epoch": 50, "text": "古い"}])], {"o/r#1": ["t", "u"]}, 100, {"o/r#1"})
        self.assertEqual([t for t, _ in out], ["t", "u"])
        self.assertIn("CI が失敗になった", out[0][1])
        self.assertNotIn("古い", out[0][1])
        self.assertEqual(gone, [])

    def test_no_change_is_silent(self):
        self.assertEqual(prs.watch_messages([self.pr([{"epoch": 50, "text": "古い"}])], {"o/r#1": ["t"]}, 100, {"o/r#1"}), ([], []))

    def test_vanished_pr_notifies_once(self):
        out, gone = prs.watch_messages([], {"o/r#1": ["t"]}, 100, {"o/r#1"})
        self.assertEqual(len(out), 1)
        self.assertIn("マージ", out[0][1])
        self.assertEqual(gone, ["o/r#1"])

    def test_never_seen_pr_is_not_reported_vanished(self):
        self.assertEqual(prs.watch_messages([], {"o/r#1": ["t"]}, 100, set()), ([], []))


class RowsFile(unittest.TestCase):
    def test_watch_flag_survives_add_and_remove(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "t").mkdir()
            w = prs.Watcher(Path(root) / "state.json", __import__("threading").Event(), 0)
            w.work_root = root
            w.data["prs"] = [{"repo": "o/r", "number": 1, "title": "x", "url": "u", "changes": []}]
            self.assertEqual(w.add_pr("t", "https://github.com/o/r/pull/1")[0], 200)
            self.assertEqual(w.set_watch("t", "o/r", 1, True)[0], 200)
            self.assertEqual(w.watched(), {"o/r#1": ["t"]})
            self.assertEqual(w.add_pr("t", "https://github.com/o/r/pull/2")[0], 200)
            self.assertEqual(w.watched(), {"o/r#1": ["t"]})
            self.assertEqual(w.set_watch("t", "o/r", 2, True)[0], 400)
            self.assertEqual(w.set_watch("t", "o/r", 9, False)[0], 404)
            w.clear_watch("o/r#1")
            self.assertEqual(w.watched(), {})
            self.assertEqual(w.remove_pr("t", "o/r", 1)[0], 200)
            self.assertEqual([r["number"] for r in prs.read_rows(Path(root) / "t")], [2])


class ClosedStub(unittest.TestCase):
    def test_closed_state_shows_on_stub(self):
        with tempfile.TemporaryDirectory() as root:
            make(root, "t", '{"prs": [{"url": "https://github.com/o/r/pull/9"}]}')
            data = {"prs": [], "closed": {"o/r#9": {"state": "MERGED", "title": "直した"}}}
            out = prs.with_tasks(data, root, "t")
            self.assertEqual([(p["merged"], p["closed"], p["title"]) for p in out["prs"]], [(True, False, "直した")])
            out = prs.with_tasks({"prs": [], "closed": {}}, root, "t")
            self.assertEqual([(p["merged"], p["closed"]) for p in out["prs"]], [(False, False)])


class CheckRollup(unittest.TestCase):
    def run_node(self, name, conclusion, started, status="COMPLETED"):
        return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion, "detailsUrl": "u", "startedAt": started}

    def test_only_the_latest_run_per_name_counts(self):
        nodes = [self.run_node("label", "CANCELLED", "2026-12-10T01:00:00Z"), self.run_node("label", "CANCELLED", "2026-12-10T01:01:00Z"), self.run_node("label", "SUCCESS", "2026-12-10T01:02:00Z"), self.run_node("test", "FAILURE", "2026-12-10T01:00:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["test"])
        self.assertEqual(out["total"], 2)

    def test_a_newer_failure_is_kept(self):
        nodes = [self.run_node("label", "SUCCESS", "2026-12-10T01:00:00Z"), self.run_node("label", "FAILURE", "2026-12-10T01:05:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["label"])

    def test_state_follows_the_latest_runs_not_the_rollup(self):
        nodes = [self.run_node("label", "FAILURE", "2026-12-10T01:00:00Z"), self.run_node("label", "SUCCESS", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual((out["state"], out["failed"]), ("SUCCESS", []))
