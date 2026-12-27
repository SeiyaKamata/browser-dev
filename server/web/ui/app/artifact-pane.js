import { artifactBase } from "../api.js";
import { el } from "../dom.js";
import { createGrip } from "./grip.js";

const SPLIT_KEY = "bdev-split-open";
const PANE_KEY = "bdev-pane-width";
const FOLD_KEY = "bdev-chat-folded";
const MIN_PANE = 280;
const MIN_CHAT = 360;

let splitOpen = false;
try { splitOpen = localStorage.getItem(SPLIT_KEY) === "1"; } catch {}

// 再読み込みで同じページを開くための控え。このタブの間だけ持つ
const pageKey = (home) => `bdev-pane-url:${home}`;
function savedPage(home) {
  try {
    const saved = sessionStorage.getItem(pageKey(home));
    return saved?.startsWith(`${artifactBase}/`) ? saved : home;
  } catch { return home; }
}

window.addEventListener("message", (e) => {
  const frame = document.querySelector("iframe.pane");
  if (!frame || e.source !== frame.contentWindow || e.data?.type !== "bdev-location") return;
  if (!String(e.data.url).startsWith(`${artifactBase}/`)) return;
  frame.dataset.url = e.data.url;
  try { sessionStorage.setItem(pageKey(frame.dataset.home), e.data.url); } catch {}
});

// 会話の横に並べる成果物の枠
export function createArtifactPane(cols, url) {
  const button = el("button", { className: "split", title: "成果物を会話の横に表示する" });
  const foldButton = el("button", { className: "foldchat", type: "button", title: "会話を畳んで、成果物を広く見る" });
  const setFolded = (folded) => {
    cols.classList.toggle("nochat", folded);
    foldButton.textContent = folded ? "会話を出す" : "会話を畳む";
  };
  const storedFold = () => {
    try { return localStorage.getItem(FOLD_KEY) === "1"; } catch { return false; }
  };
  const toggleChat = () => {
    if (!cols.querySelector(".pane")) return;
    const folded = !cols.classList.contains("nochat");
    try { localStorage.setItem(FOLD_KEY, folded ? "1" : ""); } catch {}
    setFolded(folded);
  };
  foldButton.addEventListener("click", toggleChat);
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
    if (open) {
      const frame = el("iframe", { className: "pane", src: savedPage(url), title: "成果物" });
      frame.dataset.home = url;
      cols.append(paneGrip, frame);
    }
    button.textContent = open ? "横を閉じる" : "横に開く";
    foldButton.hidden = !open;
    setFolded(open && storedFold());
  };
  button.addEventListener("click", () => {
    splitOpen = !cols.querySelector(".pane");
    try { localStorage.setItem(SPLIT_KEY, splitOpen ? "1" : ""); } catch {}
    // 横を閉じたら手順書に戻す。消えたページを控えたままにしないための逃げ道でもある
    if (!splitOpen) try { sessionStorage.removeItem(pageKey(url)); } catch {}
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
  // 許可の確認のように、見落とせないものが出たときは、記憶を変えずに会話を出す
  return { button, foldButton, toggleChat, showChat: () => setFolded(false), mount, pageUrl, ensure: () => { if (!cols.querySelector(".pane")) showPane(true); } };
}
