import { el } from "../dom.js";

const PRS_TAB = "bdev-prs";

function openTab(task = "") {
  const win = window.open("", PRS_TAB);
  if (!win) return;
  let loaded = false;
  try {
    loaded = win.location.href !== "about:blank";
  } catch {
    loaded = true;
  }
  if (!loaded) win.location.href = task ? `/prs.html?task=${encodeURIComponent(task)}` : "/prs.html";
  win.focus();
}

export function isPrsOpen() {
  return Boolean(document.querySelector(".prsmodal"));
}

function openModal(task = "") {
  if (isPrsOpen()) return;
  const close = () => {
    modal.remove();
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("message", onMessage);
  };
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    close();
  };
  const onMessage = (e) => {
    if (!e.data) return;
    if (e.data.type === "close-prs") close();
    if (e.data.type === "open-prs-tab") {
      close();
      openTab(task);
    }
  };
  const frame = el("iframe", { src: `/prs.html?embed=1${task ? `&task=${encodeURIComponent(task)}` : ""}`, title: "PR 一覧" });
  const modal = el("div", { className: "prsmodal" }, [el("div", { className: "prsbox" }, [frame])]);
  modal.addEventListener("mousedown", (e) => { if (e.target === modal) close(); });
  document.addEventListener("keydown", onKey, true);
  window.addEventListener("message", onMessage);
  document.body.append(modal);
  frame.addEventListener("load", () => frame.focus());
}

export function openPrs(newTab, task = "") {
  if (newTab) openTab(task);
  else openModal(task);
}

export function togglePrs(task = "") {
  if (isPrsOpen()) window.postMessage({ type: "close-prs" }, "*");
  else openModal(task);
}
