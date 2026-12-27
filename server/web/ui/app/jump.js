import { el } from "../dom.js";

// 会話を上へさかのぼったときに出る、末尾へ戻るボタン
export function createJumpButton(log) {
  const node = el("button", { type: "button", className: "jumplatest", title: "最新へ移動する", ariaLabel: "最新へ移動する", hidden: true });
  node.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12l7 7 7-7"/></svg>';
  const update = () => { node.hidden = log.scrollHeight - log.scrollTop - log.clientHeight < 120; };
  // 入力欄の選択を外すと、キーボードが閉じてしまう
  node.addEventListener("mousedown", (e) => e.preventDefault());
  node.addEventListener("click", () => { log.scrollTop = log.scrollHeight; });
  log.addEventListener("scroll", update, { passive: true });
  new ResizeObserver(update).observe(log);
  return { node, update };
}
