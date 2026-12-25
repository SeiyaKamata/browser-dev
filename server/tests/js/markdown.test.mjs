import assert from "node:assert/strict";
import { test } from "node:test";
import { shape } from "./setup.mjs";

const { renderMarkdown } = await import("../../web/ui/markdown.js");
const render = (text) => renderMarkdown(text).map(shape);
const link = (href, label) => ["a", { href, target: "_blank", rel: "noopener noreferrer" }, label];

test("見出しと段落。段落の中の改行は br になる", () => {
  assert.deepEqual(render("## 題\n\n一行目\n二行目"), [["h2", {}, "題"], ["p", {}, "一行目", ["br", {}], "二行目"]]);
});

test("コードの囲みの中は、記号を解釈しない", () => {
  assert.deepEqual(render("```js\n**a**\n# b\n```"), [["pre", {}, ["code", {}, "**a**\n# b"]]]);
});

test("入れ子の箇条書きは、親の項目の中に入る", () => {
  assert.deepEqual(render("- a\n  1. b\n- c"), [
    ["ul", {}, ["li", {}, "a", ["ol", {}, ["li", {}, "b"]]], ["li", {}, "c"]],
  ]);
});

test("表", () => {
  assert.deepEqual(render("| x | y |\n|---|---|\n| 1 | `2` |"), [
    ["table", {},
      ["thead", {}, ["tr", {}, ["th", {}, "x"], ["th", {}, "y"]]],
      ["tbody", {}, ["tr", {}, ["td", {}, "1"], ["td", {}, ["code", {}, "2"]]]]],
  ]);
});

test("URL の後ろの句読点と、対にならない閉じ括弧は、リンクに含めない", () => {
  assert.deepEqual(render("(https://example.com/a_(b))."), [
    ["p", {}, "(", link("https://example.com/a_(b)", "https://example.com/a_(b)"), ")."],
  ]);
});

test("http でないリンク先は、リンクにしない", () => {
  assert.deepEqual(render("[x](javascript:alert)"), [["p", {}, "[x](javascript:alert)"]]);
});

test("HTML のタグは、文字のまま出す", () => {
  assert.deepEqual(render("<img src=x onerror=y>"), [["p", {}, "<img src=x onerror=y>"]]);
});
