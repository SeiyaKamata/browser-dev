import { artifactBase } from "../api.js";
import { el } from "../dom.js";
import { createGrip } from "./grip.js";

const SPLIT_KEY = "bdev-split-open";
const PANE_KEY = "bdev-pane-width";
const MIN_PANE = 280;
const MIN_CHAT = 360;

let splitOpen = false;
try { splitOpen = localStorage.getItem(SPLIT_KEY) === "1"; } catch {}

window.addEventListener("message", (e) => {
  const frame = document.querySelector("iframe.pane");
  if (!frame || e.source !== frame.contentWindow || e.data?.type !== "bdev-location") return;
  if (String(e.data.url).startsWith(`${artifactBase}/`)) frame.dataset.url = e.data.url;
});

// 会話の横に並べる成果物の枠
export function createArtifactPane(cols, url) {
  const button = el("button", { className: "split", title: "成果物を会話の横に表示する" });
  const setPaneWidth = (px) => {
    cols.classList.toggle("sized", px != null);
    if (px == null) return;
    const max = Math.max(MIN_PANE, cols.getBoundingClientRect().width - MIN_CHAT);
    cols.style.setProperty("--pane-w", `${Math.min(max, Math.max(MIN_PANE, Math.round(px)))}px`);
  };
  const savePaneWidth = (px) => {
    try { localStorage.setItem(PANE_KEY, px == null ? "" : String(px)); } catch {}
  };
  const paneGrip = createGrip({
    drag: (x) => setPaneWidth(cols.getBoundingClientRect().right - x),
    done: () => savePaneWidth(Math.round(cols.querySelector(".pane").getBoundingClientRect().width)),
    reset: () => { setPaneWidth(null); savePaneWidth(null); },
  });
  const showPane = (open) => {
    cols.querySelector(".pane")?.remove();
    paneGrip.remove();
    document.body.classList.remove("resizing");
    if (open) cols.append(paneGrip, el("iframe", { className: "pane", src: url, title: "成果物" }));
    button.textContent = open ? "横を閉じる" : "横に開く";
  };
  button.addEventListener("click", () => {
    splitOpen = !cols.querySelector(".pane");
    try { localStorage.setItem(SPLIT_KEY, splitOpen ? "1" : ""); } catch {}
    showPane(splitOpen);
  });
  // 保存した幅は cols の実際の幅で丸めるので、cols を画面に置いてから呼ぶ
  const mount = () => {
    try {
      const saved = Number(localStorage.getItem(PANE_KEY));
      if (saved) setPaneWidth(saved);
    } catch {}
    showPane(splitOpen);
  };
  const pageUrl = () => cols.querySelector(".pane")?.dataset.url || url;
  return { button, mount, pageUrl, ensure: () => { if (!cols.querySelector(".pane")) showPane(true); } };
}
