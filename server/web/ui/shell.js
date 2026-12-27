import { config, urlOfPath } from "./api.js";
import { narrow } from "./viewport.js";

function rewrite(value) {
  if (typeof value !== "string" || !value.startsWith("file://")) return value;
  let path;
  try { path = decodeURIComponent(value.slice("file://".length)); } catch { return value; }
  return urlOfPath(path);
}

function patchSetter(proto, prop) {
  const desc = Object.getOwnPropertyDescriptor(proto, prop);
  if (!desc || !desc.set) return;
  Object.defineProperty(proto, prop, { ...desc, set(v) { desc.set.call(this, rewrite(v)); } });
}

export function rewriteLegacyUrls() {
  if (window.__bdevRewrite) return;
  window.__bdevRewrite = true;
  patchSetter(HTMLImageElement.prototype, "src");
  patchSetter(HTMLIFrameElement.prototype, "src");
  patchSetter(HTMLAnchorElement.prototype, "href");
  const setAttribute = Element.prototype.setAttribute;
  Element.prototype.setAttribute = function (name, value) {
    return setAttribute.call(this, name, name === "src" || name === "href" ? rewrite(value) : value);
  };
  const fix = (node) => {
    if (node.nodeType !== 1) return;
    for (const attr of ["src", "href"]) {
      const v = node.getAttribute && node.getAttribute(attr);
      if (v && v.startsWith("file://")) node.setAttribute(attr, v);
    }
    if (node.querySelectorAll) node.querySelectorAll('[src^="file://"],[href^="file://"]').forEach(fix);
  };
  new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "attributes") fix(r.target);
      else r.addedNodes.forEach(fix);
    }
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["src", "href"], childList: true, subtree: true });
  fix(document.documentElement);
}

// ソフトウェアキーボードは画面の高さを変えないので、見えている範囲に合わせて縮める
function followViewport(node) {
  const viewport = window.visualViewport;
  if (!viewport) return;
  const fit = () => {
    node.style.marginTop = narrow.matches ? `${viewport.offsetTop}px` : "";
    node.style.height = narrow.matches ? `${viewport.height}px` : "";
  };
  viewport.addEventListener("resize", fit);
  viewport.addEventListener("scroll", fit);
  narrow.addEventListener("change", fit);
  fit();
}

let overlay = null;
function showOverlay() {
  if (!overlay) {
    const back = Object.assign(document.createElement("div"), { className: "bdev-term-back", hidden: true });
    const panel = Object.assign(document.createElement("div"), { className: "bdev-term-panel" });
    const close = Object.assign(document.createElement("button"), { className: "bdev-term-close", type: "button", textContent: "×", title: "閉じる。実行中のコマンドは止まりません" });
    const frame = Object.assign(document.createElement("iframe"), { title: "ターミナル" });
    const hide = () => { back.hidden = true; };
    close.addEventListener("click", hide);
    back.addEventListener("mousedown", (e) => { if (e.target === back) hide(); });
    panel.append(close, frame);
    back.append(panel);
    document.body.append(back);
    followViewport(panel);
    overlay = { back, frame, hide };
  }
  if (!overlay.frame.getAttribute("src")) overlay.frame.setAttribute("src", "/terminal");
  overlay.back.hidden = false;
  return {
    get closed() { return overlay.back.hidden; },
    close() { overlay.hide(); },
    focus() { overlay.frame.focus(); },
  };
}

export function openTerminal() {
  if (config.scope === "app" && window.top === window) return showOverlay();
  const width = Math.min(980, screen.availWidth - 80);
  const height = Math.min(820, screen.availHeight - 80);
  const left = Math.round((screen.availWidth - width) / 2);
  const top = Math.round((screen.availHeight - height) / 2);
  const win = window.open(`http://${location.hostname}:${config.appPort}/terminal`, "bdev-terminal", `popup=yes,width=${width},height=${height},left=${left},top=${top}`);
  if (win) win.focus();
  return win;
}

let termWin = null;
export function toggleTerminal() {
  if (overlay && !overlay.back.hidden) { overlay.hide(); return; }
  if (termWin && !termWin.closed && termWin !== overlay) { termWin.close(); termWin = null; return; }
  termWin = openTerminal();
}

export function keepLinksInFrame() {
  const fix = () => {
    document.querySelectorAll('a[target="_blank"]').forEach((a) => {
      if (a.origin === location.origin) a.target = "_self";
    });
  };
  fix();
  new MutationObserver(fix).observe(document.documentElement, { childList: true, subtree: true });
}
