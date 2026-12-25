import itertools
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prstages  # noqa: E402

STAGES_JS = Path(__file__).resolve().parent.parent / "web" / "ui" / "timeline" / "stages.js"
SCRIPT = """
import { readFileSync } from "node:fs";
const { prStages } = await import(process.argv[1]);
const cases = JSON.parse(readFileSync(0, "utf-8"));
console.log(JSON.stringify(cases.map(([p, local]) => prStages(p, local).map((s) => [s.name, s.key, s.state]))));
"""


def cases():
    cis = [{"pending": 0, "state": "SUCCESS", "failed": []}, {"pending": 1, "state": "PENDING", "failed": []},
           {"pending": 0, "state": "FAILURE", "failed": [{"name": "x"}]}, {"pending": 0, "state": None, "failed": []}]
    ais = [{"reviewed": True, "sent": True}, {"reviewed": False, "sent": True}, {"reviewed": False, "sent": False}]
    rows = [None]
    for ci, ai, draft, decision, unresolved, mergeable, merged in itertools.product(
            cis, ais, (True, False), (None, "APPROVED", "CHANGES_REQUESTED"), ((0, 0), (2, 2), (2, 0), (2, None)), ("MERGEABLE", "CONFLICTING"), (False, True)):
        rows.append({"ci": ci, "ai": ai, "draft": draft, "decision": decision, "unresolved": unresolved[0], "actionable": unresolved[1],
                     "mergeable": mergeable, "merged": merged, "self_reviewed": merged})
    locals_ = [{}, {"impl": "doing", "rabbit": "skip", "self": "done"}]
    return [[p, local] for p in rows for local in locals_]


@unittest.skipUnless(shutil.which("node"), "node がない")
class SameAsScreen(unittest.TestCase):
    def test_screen_and_cli_judge_the_same_stages(self):
        given = cases()
        out = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, STAGES_JS.as_uri()], input=json.dumps(given), capture_output=True, text=True, check=True).stdout
        for (p, local), screen in zip(given, json.loads(out), strict=True):
            cli = [[s["name"], s["key"], s["state"]] for s in prstages.compute(p, local)]
            self.assertEqual(screen, cli, (p, local))


if __name__ == "__main__":
    unittest.main()
