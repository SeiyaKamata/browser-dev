import assert from "node:assert/strict";
import { test } from "node:test";
import { chunks, speechText } from "../../web/ui/speak.js";

test("コードと表は省き、記号と URL は読ませない", () => {
  const text = "## 結果\n\n- **直しました**。`a.js` です。\n\n```sh\nrm x\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n[手順](http://x/y) と http://example.com/z を見てください。";
  assert.equal(speechText(text), "結果\n直しました。a.js です。\nコードは省略します。\n表は省略します。\n手順 と リンク を見てください。");
});

test("閉じていないコードは、最後まで省く", () => {
  assert.equal(speechText("前\n```\nlet a = 1;"), "前\nコードは省略します。");
});

test("長い文は、区切って渡す", () => {
  const out = chunks("あ".repeat(200) + "。いい。" + "う".repeat(10) + "。");
  assert.ok(out.every((piece) => piece.length <= 160));
  assert.equal(out.join(""), "あ".repeat(200) + "。いい。" + "う".repeat(10) + "。");
});
