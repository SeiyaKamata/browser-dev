import { el } from "../dom.js";

// 会話の記憶の使用量。入力欄の下と、スマホのメニューに出す
export function createContextMeter() {
  const ctxFill = el("i");
  const ctxText = el("span");
  const ctxIcon = el("span", { className: "ctxicon" });
  ctxIcon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></svg>';
  const ctxNode = el("span", { className: "ctxinfo", hidden: true }, [ctxIcon, ctxText, el("span", { className: "ctxbar" }, [ctxFill])]);
  const sheetCtxText = el("span");
  const sheetCtx = el("div", { className: "mrow", hidden: true }, [el("span", { textContent: "文脈の使用量" }), sheetCtxText]);
  const draw = ({ tokens, window }) => {
    ctxNode.hidden = !window;
    sheetCtx.hidden = !window;
    if (!window) return;
    const ratio = Math.min(1, tokens / window);
    const pct = Math.round(ratio * 100);
    ctxNode.className = `ctxinfo${ratio >= 0.9 ? " danger" : ratio >= 0.7 ? " warn" : ""}`;
    ctxFill.style.width = `${Math.max(2, pct)}%`;
    ctxText.textContent = `${pct}%`;
    sheetCtxText.textContent = `${pct}%`;
    ctxNode.title = `会話の記憶の使用量 ${Math.round(tokens / 1000).toLocaleString()}k / ${Math.round(window / 1000).toLocaleString()}k トークン`;
  };
  return { node: ctxNode, row: sheetCtx, draw };
}
