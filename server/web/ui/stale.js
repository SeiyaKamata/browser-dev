import { nameOfEvent, onEvent } from "./api.js";

export function watchDocument(ctx, isBusy) {
  let banner = null;
  let timer = 0;

  function showBanner(on) {
    if (on && !banner) {
      banner = Object.assign(document.createElement("div"), { className: "cm-stale", textContent: "更新があります。入力が終わると自動で再読み込みします" });
      document.body.append(banner);
    } else if (!on && banner) {
      banner.remove();
      banner = null;
    }
  }

  function reloadWhenIdle() {
    if (timer) return;
    const tick = () => {
      if (document.querySelector("dialog[open]") || isBusy()) {
        showBanner(true);
        timer = setTimeout(tick, 1000);
        return;
      }
      try { sessionStorage.setItem(`cm-scroll:${ctx.fileKey}`, String(window.scrollY)); } catch {}
      location.reload();
    };
    timer = setTimeout(tick, 500);
  }

  onEvent((event) => {
    if (event.kind === "doc" && nameOfEvent(event) === ctx.work && event.path === ctx.fileKey) reloadWhenIdle();
  });
}

export function restoreScroll(ctx) {
  try {
    const y = sessionStorage.getItem(`cm-scroll:${ctx.fileKey}`);
    if (y === null) return;
    sessionStorage.removeItem(`cm-scroll:${ctx.fileKey}`);
    requestAnimationFrame(() => window.scrollTo(0, Number(y)));
  } catch {}
}
