import { quick, scrollsSideways, sideways, tooSmall } from "./gesture.js";
import { narrow } from "./viewport.js";

// 枠の中の指の動きは親の画面に届かないので、ここで拾って知らせる
export function reportSwipeBack() {
  const skips = (node) => Boolean(node.closest?.("input, textarea, select, [contenteditable]")) || scrollsSideways(node);
  const tell = (phase, dx = 0, quick = false) => window.parent.postMessage({ type: "bdev-swipe-back", phase, dx, quick }, "*");
  // 枠の幅だけでは、広い画面で横に並べた成果物もスマホに見えるので、端末の画面の幅も見る
  const phone = () => narrow.matches && Math.min(window.screen.width, window.screen.height) <= 720;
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
      if (tooSmall(dx, dy)) return;
      if (e.touches.length !== 1 || dx < 0 || !sideways(dx, dy)) {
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
      tell("end", 0, quick(e.timeStamp - from.at));
    }
    from = null;
  }, { passive: true });
}
