import assert from "node:assert/strict";
import { test } from "node:test";
import "./setup.mjs";

const { firstShown } = await import("../../web/ui/thread.js");

const at = (i) => `2026-01-01T00:${String(i).padStart(2, "0")}:00`;
const talk = (n) => Array.from({ length: n }, (_, i) => ({ created: at(i), status: i % 2 ? "reply" : "answered", to: i % 2 ? at(i - 1) : undefined }));

test("新しい件数だけを残して隠す", () => {
  assert.equal(firstShown(talk(50), "", 30), 20);
  assert.equal(firstShown(talk(10), "", 30), 0);
});

test("未読の始まりが古ければ、そこから表示する", () => {
  assert.equal(firstShown(talk(50), at(8), 30), 9);
  assert.equal(firstShown(talk(50), at(44), 30), 20);
});
