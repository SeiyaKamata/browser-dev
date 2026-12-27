import { isEditable, listenLeader } from "../leader.js";
import { toggleTerminal } from "../shell.js";
import { setSideHidden } from "./layout.js";

const NAV_KEY = "bdev-nav";

// space を押してから 1 文字を打つと、画面を操作する
export function createShortcuts({ selected, go, view }) {
  let nav = { current: "", previous: "" };
  try { nav = { ...nav, ...JSON.parse(localStorage.getItem(NAV_KEY) || "{}") }; } catch {}
  function noteSelection(name) {
    if (!name || nav.current === name) return;
    nav = { current: name, previous: nav.current };
    try { localStorage.setItem(NAV_KEY, JSON.stringify(nav)); } catch {}
  }
  function jumpBack() {
    const here = selected();
    const target = here && here === nav.current ? nav.previous : nav.current;
    if (target && target !== here) go(target);
  }

  function goNumber(key) {
    const card = [...document.querySelectorAll(".card.numbered")].find((node) => node.querySelector(".num")?.textContent === key);
    if (card) go(card.dataset.name);
  }
  const LEADER_ACTIONS = {
    s: () => setSideHidden(!document.body.classList.contains("side-hidden")),
    f: () => view.actions()?.toggleSplit?.(),
    c: () => view.actions()?.toggleChat?.(),
    t: () => toggleTerminal(),
    " ": jumpBack,
    i: () => view.actions()?.focus(),
    o: () => view.actions()?.openTab?.(),
    ...Object.fromEntries([..."1234567890"].map((digit) => [digit, () => goNumber(digit)])),
  };
  const act = (key) => { if (Object.hasOwn(LEADER_ACTIONS, key)) LEADER_ACTIONS[key](); };
  listenLeader(act);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !e.isComposing && isEditable(e.target)) e.target.blur();
  });
  // 成果物の枠の中で打ったキーは、枠の中のページから届く
  window.addEventListener("message", (e) => {
    const frame = document.querySelector("iframe.pane");
    if (!frame || e.source !== frame.contentWindow || e.data?.type !== "bdev-leader") return;
    window.focus();
    act(e.data.key);
  });

  return { noteSelection };
}
