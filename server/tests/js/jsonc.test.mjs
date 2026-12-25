import assert from "node:assert/strict";
import { test } from "node:test";
import "./setup.mjs";

const { parseJsonc } = await import("../../web/ui/app/model.js");

test("行のコメントと、囲みのコメントを除く", () => {
  assert.deepEqual(parseJsonc('// 先頭\n{ "a": 1, /* 途中 */ "b": 2 } // 末尾'), { a: 1, b: 2 });
});

test("文字列の中の // と /* は、残す", () => {
  assert.deepEqual(parseJsonc('{ "u": "https://x/*y*/", "q": "\\"//" }'), { u: "https://x/*y*/", q: '"//' });
});

test("壊れた中身は、例外にする", () => {
  assert.throws(() => parseJsonc("{ \"a\": "), SyntaxError);
});
