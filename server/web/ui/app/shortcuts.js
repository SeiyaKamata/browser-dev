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

  const isEditable = (node) => Boolean(node && node.closest && node.closest("input, textarea, select, [contenteditable]"));
  function goNumber(key) {
    const card = [...document.querySelectorAll(".card.numbered")].find((node) => node.querySelector(".num")?.textContent === key);
    if (card) go(card.dataset.name);
  }
  const LEADER_ACTIONS = {
    s: () => setSideHidden(!document.body.classList.contains("side-hidden")),
    f: () => view.actions()?.toggleSplit?.(),
    t: () => toggleTerminal(),
    " ": jumpBack,
    i: () => view.actions()?.focus(),
    o: () => view.actions()?.openTab?.(),
    ...Object.fromEntries([..."1234567890"].map((digit) => [digit, () => goNumber(digit)])),
  };
  let leaderTimer = 0;
  let leaderOn = false;
  const endLeader = () => { leaderOn = false; clearTimeout(leaderTimer); };
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Escape") {
      endLeader();
      if (isEditable(e.target)) e.target.blur();
      return;
    }
    if (leaderOn) {
      e.preventDefault();
      endLeader();
      const action = LEADER_ACTIONS[e.key];
      if (action && !e.metaKey && !e.ctrlKey && !e.altKey) action();
      return;
    }
    if (e.key !== " " || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.repeat || isEditable(e.target)) return;
    e.preventDefault();
    if (["BUTTON", "A"].includes(document.activeElement?.tagName)) document.activeElement.blur();
    leaderOn = true;
    leaderTimer = setTimeout(endLeader, 1500);
  });
  document.addEventListener("keyup", (e) => {
    if (e.key === " " && !isEditable(e.target)) e.preventDefault();
  });

  return { noteSelection };
}
