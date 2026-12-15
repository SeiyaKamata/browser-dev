import os
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import timeline  # noqa: E402


class Timeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, title, **kw):
        return timeline.apply(self.dir, [{"op": "add", "title": title, **kw}])["results"][0]

    def order(self):
        return [i["id"] for i in timeline.load(self.dir)["items"]]

    def test_add_and_before(self):
        a, b = self.add("a"), self.add("b")
        c = self.add("c", before=b)
        self.assertEqual(self.order(), [a, c, b])

    def test_item_rev_detects_conflict_only_on_that_item(self):
        a, b = self.add("a"), self.add("b")
        rev = timeline.load(self.dir)["items"][0]["rev"]
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"status": "doing"}}], "ai")
        with self.assertRaises(timeline.TimelineError) as ctx:
            timeline.apply(self.dir, [{"op": "set", "id": a, "item_rev": rev, "fields": {"title": "x"}}], "human")
        self.assertEqual(ctx.exception.status, 409)
        timeline.apply(self.dir, [{"op": "set", "id": b, "item_rev": 1, "fields": {"title": "y"}}], "human")

    def test_failed_batch_changes_nothing(self):
        before = timeline.load(self.dir)["rev"]
        with self.assertRaises(timeline.TimelineError):
            timeline.apply(self.dir, [{"op": "add", "title": "ok"}, {"op": "set", "id": "nope", "fields": {}}])
        after = timeline.load(self.dir)
        self.assertEqual((after["rev"], after["items"]), (before, []))

    def test_validation(self):
        for op in ({"op": "add", "title": " "}, {"op": "add", "title": "t", "status": "x"}, {"op": "add", "title": "t", "before": "i99"}):
            with self.assertRaises(timeline.TimelineError):
                timeline.apply(self.dir, [op])

    def test_instruction_field(self):
        a = self.add("a")
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"instruction": "先に X を確かめて"}}], "human")
        item = timeline.load(self.dir)["items"][0]
        self.assertEqual(item["instruction"], "先に X を確かめて")

    def test_group_field(self):
        a = self.add("a")
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"group": "  PR1 "}}])
        self.assertEqual(timeline.load(self.dir)["items"][0]["group"], "PR1")
        with self.assertRaises(timeline.TimelineError):
            timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"group": "x" * 61}}])

    def test_pr_item_is_added_once(self):
        op = {"op": "add", "kind": "pr", "title": "r #1", "pr": "https://github.com/o/r/pull/1"}
        first = timeline.apply(self.dir, [op])["results"][0]
        second = timeline.apply(self.dir, [op])["results"][0]
        self.assertEqual(first, second)
        self.assertEqual(len(timeline.load(self.dir)["items"]), 1)

    def test_pr_must_be_a_github_pr_url(self):
        a = self.add("a")
        for bad in ("javascript:alert(1)", "https://example.com/x", "https://github.com/o/r/pull/1/../x"):
            with self.assertRaises(timeline.TimelineError):
                timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"pr": bad}}])
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"pr": "https://github.com/o/r/pull/1"}}])
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"pr": ""}}])

    def test_stages_field(self):
        a = self.add("a")
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"stages": {"impl": "done", "rabbit": "doing"}}}])
        self.assertEqual(timeline.load(self.dir)["items"][0]["stages"], {"impl": "done", "rabbit": "doing"})
        for bad in ({"x": "done"}, {"impl": "nope"}, "done"):
            with self.assertRaises(timeline.TimelineError):
                timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"stages": bad}}])

    def test_evidence_field(self):
        ident = self.add("PR", kind="pr")
        timeline.apply(self.dir, [{"op": "set", "id": ident, "fields": {"evidence": {"self": ["a.html", "a.html", "b.html"], "ai": []}}}])
        item = timeline.load(self.dir)["items"][0]
        self.assertEqual(item["evidence"], {"self": ["a.html", "b.html"]})
        for bad in ({"qa": ["a.html"]}, {"self": ["../a.html"]}, {"self": "a.html"}, {"self": [".hidden.html"]}, ["a.html"]):
            with self.assertRaises(timeline.TimelineError):
                timeline.apply(self.dir, [{"op": "set", "id": ident, "fields": {"evidence": bad}}])

    def test_remove(self):
        a = self.add("a")
        b = self.add("b")
        timeline.apply(self.dir, [{"op": "remove", "id": a}])
        self.assertEqual(self.order(), [b])

    def test_place_moves_item(self):
        a, b, c = self.add("a"), self.add("b"), self.add("c")
        timeline.apply(self.dir, [{"op": "place", "id": a, "before": None}])
        self.assertEqual(self.order(), [b, c, a])
        timeline.apply(self.dir, [{"op": "place", "id": a, "before": b}])
        self.assertEqual(self.order(), [a, b, c])

    def test_owner_defaults_and_validation(self):
        a, h = self.add("a"), self.add("h", owner="human")
        owners = {i["id"]: i["owner"] for i in timeline.load(self.dir)["items"]}
        self.assertEqual((owners[a], owners[h]), ("ai", "human"))
        with self.assertRaises(timeline.TimelineError):
            self.add("g", kind="gate")
        timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"owner": "human"}}])
        self.assertEqual(timeline.load(self.dir)["items"][0]["owner"], "human")
        with self.assertRaises(timeline.TimelineError):
            timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"owner": "robot"}}])

    def test_files_are_plain_names(self):
        a = self.add("a", files=["plan.html"])
        self.assertEqual(timeline.load(self.dir)["items"][0]["files"], ["plan.html"])
        for bad in (["../x.html"], ["a/b.html"], [".hidden"], "plan.html"):
            with self.assertRaises(timeline.TimelineError):
                timeline.apply(self.dir, [{"op": "set", "id": a, "fields": {"files": bad}}])

    def test_old_sections_and_headings_flatten_in_display_order(self):
        old = {"rev": 5, "seq": 9, "sections": [{"id": "s1", "title": "調査"}, {"id": "s2", "title": "実装"}],
               "items": [{"id": "i3", "section": "s2", "kind": "step", "status": "todo", "title": "b", "lane": "PR1", "after": ["i2"]}, {"id": "i2", "section": "s1", "kind": "step", "status": "done", "title": "a", "after": []},
                         {"id": "i7", "kind": "heading", "status": "todo", "title": "段階", "after": []}, {"id": "i8", "section": "s1", "kind": "step", "title": "c", "after": ["i7"]}]}
        (Path(self.dir) / "timeline.jsonc").write_text(json.dumps(old), encoding="utf-8")
        items = timeline.load(self.dir)["items"]
        self.assertEqual([i["title"] for i in items], ["a", "c", "b"])
        self.assertTrue(all("section" not in i and i["kind"] != "heading" for i in items))
        self.assertTrue(all("lane" not in i and "after" not in i for i in items))
        self.add("d")
        saved = json.loads(Path(self.dir, "timeline.jsonc").read_text(encoding="utf-8").split("\n", 1)[1])
        self.assertNotIn("sections", saved)

    def test_comment_header_is_ignored_on_load(self):
        self.add("a")
        self.assertTrue((Path(self.dir) / "timeline.jsonc").read_text(encoding="utf-8").startswith("//"))
        self.assertEqual(timeline.load(self.dir)["items"][0]["title"], "a")


if __name__ == "__main__":
    unittest.main()
