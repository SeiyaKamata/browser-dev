import { mountBreadcrumb } from "./breadcrumb.js";
import { pageContext } from "./page.js";
import { createSelection } from "./selection.js";
import { keepLinksInFrame, rewriteLegacyUrls } from "./shell.js";
import { restoreScroll, watchDocument } from "./stale.js";
import { createStore } from "./store.js";

const ctx = pageContext();

// 枠の中の指の動きは親の画面に届かないので、ここで拾って知らせる
function reportSwipeBack() {
  const skips = (node) => {
    for (let n = node; n instanceof Element; n = n.parentElement) {
      if (n.matches("input, textarea, select, [contenteditable]")) return true;
      if (n.scrollWidth > n.clientWidth && ["auto", "scroll"].includes(getComputedStyle(n).overflowX)) return true;
    }
    return false;
  };
  const tell = (phase, dx = 0, quick = false) => window.parent.postMessage({ type: "bdev-swipe-back", phase, dx, quick }, "*");
  // 枠の幅だけでは、広い画面で横に並べた成果物もスマホに見えるので、端末の画面の幅も見る
  const phone = () => window.matchMedia("(max-width: 720px)").matches && Math.min(window.screen.width, window.screen.height) <= 720;
  let from = null;
  document.addEventListener("touchstart", (e) => {
    const t = e.touches[0];
    if (from?.dragging) tell("cancel");
    from = phone() && e.touches.length === 1 && window.getSelection().isCollapsed && !skips(e.target) ? { x: t.clientX, y: t.clientY, at: e.timeStamp, dragging: false } : null;
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (!from) return;
    const dx = e.touches[0].clientX - from.x;
    const dy = e.touches[0].clientY - from.y;
    if (!from.dragging) {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      if (e.touches.length !== 1 || dx < Math.abs(dy) * 1.5) {
        from = null;
        return;
      }
      from.dragging = true;
    }
    e.preventDefault();
    tell("move", dx);
  }, { passive: false });
  document.addEventListener("touchcancel", () => {
    if (from?.dragging) tell("cancel");
    from = null;
  });
  document.addEventListener("touchend", (e) => {
    if (from?.dragging) {
      tell("end", 0, e.timeStamp - from.at < 300);
    }
    from = null;
  }, { passive: true });
}
if (window.parent !== window) reportSwipeBack();

function addStyles() {
  for (const name of ["thread.css", "comments.css", "style.css", "neo/comments.css"]) {
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: new URL(`./${name}`, import.meta.url).href }));
  }
}

if (ctx.rest.length) {
  addStyles();
  rewriteLegacyUrls();
  mountBreadcrumb(ctx);
  keepLinksInFrame();
  restoreScroll(ctx);

  const store = createStore(ctx);
  const selection = createSelection(ctx, store);
  store.subscribe(() => {
    selection.drawAll();
  });
  window.commentsRefresh = () => selection.refreshItems();
  await store.start();
  selection.mount();
  watchDocument(ctx, selection.hasInput);
}
