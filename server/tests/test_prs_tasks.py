import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prs  # noqa: E402
import prstages  # noqa: E402
import timeline  # noqa: E402


def make(root, name, numbers=(), watch=()):
    folder = Path(root) / name
    folder.mkdir()
    if numbers:
        ops = [{"op": "add", "kind": "pr", "title": f"r #{n}", "pr": f"https://github.com/o/r/pull/{n}", "watch": n in watch} for n in numbers]
        timeline.apply(str(folder), ops, "ai")
    return folder


class TaskLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        make(root, "a", [1])
        make(root, "b", [2, 1])
        (make(root, "c") / "timeline.jsonc").write_text("壊れた中身", encoding="utf-8")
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


class PrsNode:
    NODE = {
        "number": 7, "title": "t", "url": "http://x/7", "isDraft": True, "headRefName": "b", "headRefOid": "sha1", "updatedAt": "2026-01-01T00:00:00Z",
        "reviewDecision": None, "mergeable": "MERGEABLE", "repository": {"nameWithOwner": "o/r"}, "comments": {"totalCount": 1},
        "reviewThreads": {"nodes": []}, "latestReviews": {"nodes": []}, "commits": {"nodes": []},
    }


class Stages(unittest.TestCase):
    def pr(self, **kw):
        return {"draft": True, "unresolved": 0, "decision": None, "mergeable": "MERGEABLE", "ci": {"state": "SUCCESS", "pending": 0, "failed": []}, "ai": {"reviewed": False, "sent": False}, "self_reviewed": False, **kw}

    def states(self, p, local=None):
        return {s["name"]: s["state"] for s in prstages.compute(p, local)}

    def test_not_reviewed_draft_points_at_ai_review(self):
        out = self.states(self.pr())
        self.assertEqual((out["CI"], out["AI レビュー"], out["指摘対応"], out["Ready"]), ("done", "now", "todo", "todo"))

    def test_unresolved_after_review_needs_a_fix(self):
        out = self.states(self.pr(ai={"reviewed": True, "sent": True}, unresolved=2))
        self.assertEqual((out["AI レビュー"], out["指摘対応"]), ("done", "fail"))
        out = self.states(self.pr(ai={"reviewed": True, "sent": True}, unresolved=0))
        self.assertEqual((out["指摘対応"], out["自分のレビュー"], out["Ready"]), ("done", "now", "todo"))
        out = self.states(self.pr(ai={"reviewed": True, "sent": True}, unresolved=0, self_reviewed=True))
        self.assertEqual((out["自分のレビュー"], out["Ready"]), ("done", "now"))

    def test_threads_waiting_on_the_reviewer_are_not_a_fix(self):
        reviewed = {"reviewed": True, "sent": True}
        out = self.states(self.pr(ai=reviewed, unresolved=2, actionable=0))
        self.assertEqual(out["指摘対応"], "done")
        out = self.states(self.pr(ai=reviewed, unresolved=2, actionable=1))
        self.assertEqual(out["指摘対応"], "fail")
        out = self.states(self.pr(draft=False, ai=reviewed, unresolved=2, actionable=0))
        self.assertEqual(out["承認"], "wait")

    def test_summarize_counts_threads_whose_last_comment_is_not_mine(self):
        def thread(resolved, login):
            return {"isResolved": resolved, "comments": {"nodes": [{"author": {"login": login} if login else None}]}}
        node = dict(PrsNode.NODE, reviewThreads={"nodes": [thread(False, "Me"), thread(False, "reviewer"), thread(False, None), thread(True, "reviewer")]})
        out = prs.summarize(node, "me")
        self.assertEqual((out["unresolved"], out["actionable"]), (3, 2))

    def test_local_marks_override_and_planned_starts_local(self):
        self.assertEqual(self.states(self.pr(), {"ai": "skip", "fix": "done"})["AI レビュー"], "now")
        self.assertEqual(self.states(self.pr(), {"rabbit": "skip"})["ローカル AI レビュー"], "skip")
        planned = self.states(None, {"impl": "done"})
        self.assertEqual((planned["実装"], planned["ローカル AI レビュー"], planned["PR 作成"]), ("done", "now", "todo"))

    def test_merged_stub_is_all_done_and_describe_reads_state(self):
        merged = prstages.compute(prstages.MERGED, {})
        self.assertTrue(all(s["state"] in ("done", "skip") for s in merged))
        lines = prstages.describe(None, {"state": "MERGED"}, {})
        self.assertIn("マージ済み", lines[0])
        lines = prstages.describe(self.pr(unresolved=1), None, {})
        self.assertIn("未解決 1", lines[0])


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
    def watcher(self, root):
        w = prs.Watcher(Path(root) / "state.json", __import__("threading").Event(), 0)
        w.work_root = root
        w.data["prs"] = [{"repo": "o/r", "number": 1, "title": "x", "url": "u", "changes": []}]
        return w

    def test_watch_flag_lives_on_the_card(self):
        with tempfile.TemporaryDirectory() as root:
            folder = make(root, "t", [1, 2])
            w = self.watcher(root)
            self.assertEqual(w.add_pr("t", "https://github.com/o/r/pull/1")[0], 200)
            self.assertEqual(w.set_watch("t", "o/r", 1, True)[0], 200)
            self.assertEqual(w.watched(), {"o/r#1": ["t"]})
            self.assertEqual(w.watched_counts(), {"t": 1})
            self.assertEqual(w.set_watch("t", "o/r", 2, True)[0], 400)
            self.assertEqual(w.set_watch("t", "o/r", 9, False)[0], 404)
            w.clear_watch("o/r#1")
            self.assertEqual(w.watched(), {})
            self.assertEqual([r["number"] for r in prs.read_rows(folder)], [1, 2])

    def test_removing_the_card_removes_the_pr(self):
        with tempfile.TemporaryDirectory() as root:
            folder = make(root, "t", [1, 2])
            item = prs.read_rows(folder)[0]["item"]
            timeline.apply(str(folder), [{"op": "remove", "id": item}], "human")
            self.assertEqual([r["number"] for r in prs.read_rows(folder)], [2])
            self.assertEqual(prs.task_links(root), {"o/r#2": ["t"]})

    def test_legacy_prs_jsonc_is_migrated_once(self):
        with tempfile.TemporaryDirectory() as root:
            folder = make(root, "t", [1])
            (folder / ".prs.jsonc").write_text('// メモ\n{"prs": [{"url": "https://github.com/o/r/pull/1", "watch": true}, {"url": "https://github.com/o/r/pull/5"}]}', encoding="utf-8")
            w = self.watcher(root)
            self.assertEqual(w.migrate_legacy(), 2)
            self.assertEqual([(r["number"], r["watch"]) for r in prs.read_rows(folder)], [(1, True), (5, False)])
            item = prs.read_rows(folder)[1]["item"]
            timeline.apply(str(folder), [{"op": "remove", "id": item}], "human")
            self.assertEqual(w.migrate_legacy(), 0)
            self.assertEqual([r["number"] for r in prs.read_rows(folder)], [1])


class ClosedStub(unittest.TestCase):
    def test_closed_state_shows_on_stub(self):
        with tempfile.TemporaryDirectory() as root:
            make(root, "t", [9])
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

    def test_a_cancelled_run_is_replaced_by_a_later_matrix_run_with_the_suffixed_name(self):
        nodes = [self.run_node("test", "CANCELLED", "2026-12-10T01:00:00Z"), self.run_node("test (a, ./...)", "SUCCESS", "2026-12-10T01:02:00Z"), self.run_node("test (b, ./...)", "SUCCESS", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual((out["state"], out["failed"], out["total"]), ("SUCCESS", [], 2))

    def test_a_cancelled_run_stays_failed_when_nothing_newer_replaces_it(self):
        nodes = [self.run_node("test", "CANCELLED", "2026-12-10T01:05:00Z"), self.run_node("test (a, ./...)", "SUCCESS", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["test"])

    def test_a_cancelled_matrix_leg_is_not_hidden_by_a_sibling_success(self):
        nodes = [self.run_node("test (a, ./...)", "CANCELLED", "2026-12-10T01:00:00Z"), self.run_node("test (b, ./...)", "SUCCESS", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["test (a, ./...)"])

    def test_a_skipped_run_does_not_replace_a_cancelled_one(self):
        nodes = [self.run_node("test", "CANCELLED", "2026-12-10T01:00:00Z"), self.run_node("test (a, ./...)", "SKIPPED", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["test"])

    def test_a_matrix_failure_is_not_hidden_by_a_sibling_success(self):
        nodes = [self.run_node("test (a, ./...)", "FAILURE", "2026-12-10T01:02:00Z"), self.run_node("test (b, ./...)", "SUCCESS", "2026-12-10T01:03:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["test (a, ./...)"])

    def test_a_newer_failure_is_kept(self):
        nodes = [self.run_node("label", "SUCCESS", "2026-12-10T01:00:00Z"), self.run_node("label", "FAILURE", "2026-12-10T01:05:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual([f["name"] for f in out["failed"]], ["label"])

    def test_state_follows_the_latest_runs_not_the_rollup(self):
        nodes = [self.run_node("label", "FAILURE", "2026-12-10T01:00:00Z"), self.run_node("label", "SUCCESS", "2026-12-10T01:02:00Z")]
        out = prs.summarize_checks({"state": "FAILURE", "contexts": {"nodes": nodes}})
        self.assertEqual((out["state"], out["failed"]), ("SUCCESS", []))
