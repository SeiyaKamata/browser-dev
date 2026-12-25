import { flicked, quick, scrollsSideways, sideways, tooSmall } from "../gesture.js";
import { narrow } from "../viewport.js";

export function createSwipe({ main, view, selected, setDrawer }) {
  // 画面の左端は Safari の「戻る」が使う
  const SWIPE_EDGE = 24;
  const SETTLE_MS = 180;
  function clearSwipe() {
    main.style.transform = "";
    main.style.transition = "";
    main.querySelector(".cols")?.classList.remove("tabbing");
    for (const node of main.querySelectorAll(".chatcol, .pane")) node.style.transform = node.style.transition = "";
  }
  // 会話を左端に、成果物をその右に並べた帯の、表示位置をずらす
  function slideTabs(x) {
    const chat = main.querySelector(".chatcol");
    const pane = main.querySelector(".pane");
    if (chat) chat.style.transform = `translateX(${x}px)`;
    if (pane) pane.style.transform = `translateX(${main.clientWidth + x}px)`;
  }
  function settleTabs(art, change) {
    for (const node of main.querySelectorAll(".chatcol, .pane")) node.style.transition = `transform ${SETTLE_MS}ms ease-out`;
    slideTabs((change ? !art : art) ? -main.clientWidth : 0);
    setTimeout(() => {
      if (change) view.actions()?.setArt(!art);
      clearSwipe();
    }, SETTLE_MS);
  }
  let artifactShift = 0;
  function dragChatFromArtifact({ phase, dx, quick: isQuick }) {
    const cols = main.querySelector(".cols");
    if (!cols) return;
    const dragging = cols.classList.contains("tabbing");
    if (phase === "move") {
      if (!dragging) {
        artifactShift = 0;
        cols.classList.add("tabbing");
      }
      // dx は成果物の枠の中で測った値で、枠を動かした分だけ小さくなるので足し戻す
      artifactShift = Math.min(main.clientWidth, Math.max(0, artifactShift + dx));
      slideTabs(-main.clientWidth + artifactShift);
      return;
    }
    if (!dragging) return;
    const flick = flicked(isQuick, artifactShift);
    settleTabs(true, phase === "end" && (flick || artifactShift > main.clientWidth * 0.35));
  }
  // 一覧を開いている間、会話が右端に残る幅
  const peek = () => parseFloat(getComputedStyle(document.body).getPropertyValue("--peek")) || 0;
  document.addEventListener("touchstart", (e) => {
    if (!narrow.matches || !selected() || e.touches.length !== 1 || main.querySelector(".cols.tabbing")) return;
    const drawer = document.body.classList.contains("drawer");
    if (!drawer && !main.contains(e.target)) return;
    const from = e.touches[0];
    if (from.clientX < SWIPE_EDGE || !window.getSelection().isCollapsed || scrollsSideways(e.target, main)) return;
    // 触れた要素は途中の再描画で画面から外れることがあり、その後のイベントは document まで届かない
    const target = e.target;
    const startedAt = e.timeStamp;
    const art = document.body.classList.contains("m-art");
    let mode = "";
    let dx = 0;
    const stop = () => {
      target.removeEventListener("touchmove", move);
      target.removeEventListener("touchend", end);
      target.removeEventListener("touchcancel", cancel);
    };
    const move = (ev) => {
      const t = ev.touches[0];
      dx = t.clientX - from.clientX;
      const dy = t.clientY - from.clientY;
      if (!mode) {
        if (tooSmall(dx, dy)) return;
        if (ev.touches.length !== 1 || !sideways(dx, dy)) return stop();
        if (drawer ? dx > 0 : art && dx < 0) return stop();
        if (drawer) mode = "close";
        else mode = !art && dx > 0 ? "open" : "tab";
        if (mode === "tab") {
          const cols = main.querySelector(".cols");
          if (!cols) return stop();
          view.actions()?.ensurePane();
          cols.classList.add("tabbing");
        } else main.style.transition = "none";
      }
      ev.preventDefault();
      if (mode === "tab") return slideTabs(art ? -main.clientWidth + Math.max(0, dx) : Math.min(0, dx));
      const opened = main.clientWidth - peek();
      const x = mode === "open" ? dx : opened + dx;
      main.style.transform = `translateX(${Math.min(opened, Math.max(0, x))}px)`;
    };
    const finish = (cancelled, at) => {
      stop();
      if (!mode) return;
      const toward = mode === "close" || (mode === "tab" && !art) ? -dx : dx;
      const flick = flicked(quick(at - startedAt), toward);
      const change = !cancelled && (flick || toward > main.clientWidth * 0.35);
      if (mode === "tab") return settleTabs(art, change);
      main.style.transition = "";
      setDrawer(mode === "open" ? change : !change);
      main.style.transform = "";
    };
    const end = (ev) => finish(false, ev.timeStamp);
    const cancel = (ev) => finish(true, ev.timeStamp);
    target.addEventListener("touchmove", move, { passive: false });
    target.addEventListener("touchend", end);
    target.addEventListener("touchcancel", cancel);
  }, { passive: true });
  main.addEventListener("click", () => {
    if (narrow.matches && document.body.classList.contains("drawer")) setDrawer(false);
  });

  return { clear: clearSwipe, dragFromArtifact: dragChatFromArtifact };
}
