// 画面のモジュールは読み込み時に fetch と document を使うので、import より先に偽物を置く
class Node {
  constructor(tag) {
    this.tag = tag;
    this.childNodes = [];
  }
  append(...nodes) {
    this.childNodes.push(...nodes);
  }
}

globalThis.document = { createElement: (tag) => new Node(tag), createTextNode: (text) => text };
globalThis.location = { hostname: "localhost" };
globalThis.fetch = async () => ({ ok: true, json: async () => ({ workRoot: "/work/_work", artifactPort: 8771 }) });

// 要素を [タグ, 属性, ...子] の形にする
export function shape(node) {
  if (typeof node === "string") return node;
  const { tag, childNodes, textContent, ...props } = node;
  return [tag, props, ...(textContent === undefined ? [] : [textContent]), ...childNodes.map(shape)];
}
