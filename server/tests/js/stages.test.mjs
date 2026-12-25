import assert from "node:assert/strict";
import { test } from "node:test";

const { prState, prStages } = await import("../../web/ui/timeline/stages.js");
const base = { ci: { pending: 0, state: "SUCCESS", failed: [] }, unresolved: 0, decision: null, draft: false, mergeable: "MERGEABLE", self_reviewed: false, ai: { reviewed: true, sent: true } };
const states = (p, local) => prStages(p, local).map((s) => s.state).join(" ");

test("PR を作る前は、実装が次になる", () => {
  assert.equal(states(null), "now todo todo todo todo todo todo todo todo todo");
});

test("CI の失敗と競合は、要対応にする", () => {
  assert.equal(prStages({ ...base, ci: { pending: 0, state: "FAILURE", failed: [{ name: "x" }] } })[3].state, "fail");
  assert.equal(prStages({ ...base, mergeable: "CONFLICTING" })[3].state, "fail");
  assert.deepEqual(prState({ ...base, mergeable: "CONFLICTING" }), ["要修正", "danger"]);
});

test("マージ済みは、不要にした段階を除いて済みになる", () => {
  const merged = { ...base, merged: true, decision: "APPROVED", self_reviewed: true };
  assert.equal(states(merged, { rabbit: "skip" }), "done skip done done done done done done done done");
});
