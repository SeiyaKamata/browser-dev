import { api, config, nameOfEvent, onEvent } from "../api.js";
import { toggleTerminal } from "../shell.js";
import { el } from "../dom.js";
import { loadAll, loadStatus, state } from "./model.js";
import { createSidebar } from "./sidebar.js";
import { createWorkView } from "./workview.js";

const side = document.getElementById("side");
const rail = document.getElementById("rail");
const main = document.getElementById("main");

const SIDE_KEY = "bdev-side-hidden";
const NAV_KEY = "bdev-nav";
const selectedName = () => decodeURIComponent(location.hash.replace(/^#\/?/, ""));
const go = (name) => { location.hash = `#/${encodeURIComponent(name)}`; };

function setSideHidden(hidden) {
  document.body.classList.toggle("side-hidden", hidden);
  try { localStorage.setItem(SIDE_KEY, hidden ? "1" : ""); } catch {}
}
try { setSideHidden(localStorage.getItem(SIDE_KEY) === "1"); } catch {}

const WIDTH_KEY = "bdev-side-width";
const MIN_SIDE = 200;
const MAX_SIDE = 480;
const clampSide = (px) => Math.min(MAX_SIDE, Math.max(MIN_SIDE, Math.round(px)));

function setSideWidth(px) {
  if (px == null) {
    document.documentElement.style.removeProperty("--side-w");
    try { localStorage.removeItem(WIDTH_KEY); } catch {}
    return;
  }
  document.documentElement.style.setProperty("--side-w", `${clampSide(px)}px`);
}
try {
  const saved = Number(localStorage.getItem(WIDTH_KEY));
  if (saved) setSideWidth(saved);
} catch {}

function createSideGrip() {
  const grip = el("div", { id: "side-grip", role: "separator", ariaOrientation: "vertical", title: "ドラッグで幅を変える。ダブルクリックで元に戻す" });
  grip.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    grip.classList.add("dragging");
    document.body.classList.add("side-resizing");
  });
  grip.addEventListener("pointermove", (e) => {
    if (!grip.hasPointerCapture(e.pointerId)) return;
    setSideWidth(e.clientX - side.getBoundingClientRect().left);
  });
  const finish = (e) => {
    if (!grip.hasPointerCapture(e.pointerId)) return;
    grip.releasePointerCapture(e.pointerId);
    grip.classList.remove("dragging");
    document.body.classList.remove("side-resizing");
    try { localStorage.setItem(WIDTH_KEY, String(Math.round(side.getBoundingClientRect().width))); } catch {}
  };
  grip.addEventListener("pointerup", finish);
  grip.addEventListener("pointercancel", finish);
  grip.addEventListener("dblclick", () => setSideWidth(null));
  return grip;
}
side.after(createSideGrip());

let nav = { current: "", previous: "" };
try { nav = { ...nav, ...JSON.parse(localStorage.getItem(NAV_KEY) || "{}") }; } catch {}
function noteSelection(name) {
  if (!name || nav.current === name) return;
  nav = { current: name, previous: nav.current };
  try { localStorage.setItem(NAV_KEY, JSON.stringify(nav)); } catch {}
}
function jumpBack() {
  const here = selectedName();
  const target = here && here === nav.current ? nav.previous : nav.current;
  if (target && target !== here) go(target);
}

let focusInputNext = false;
const view = createWorkView(main);
const sidebar = createSidebar(side, rail, {
  selected: selectedName,
  open: (name) => { focusInputNext = true; go(name); },
  reload: reloadAll,
  setSideHidden,
});

async function reloadAll() {
  await loadAll();
  sidebar.draw();
}

async function renderMain() {
  const wantFocus = focusInputNext;
  focusInputNext = false;
  const name = selectedName();
  noteSelection(name);
  sidebar.markSelected();
  await view.render(name, wantFocus);
  sidebar.drawQueueBadge();
}

window.addEventListener("hashchange", renderMain);

const isEditable = (node) => Boolean(node && node.closest && node.closest("input, textarea, select, [contenteditable]"));
function goNumber(key) {
  const card = [...document.querySelectorAll(".card.numbered")].find((node) => node.querySelector(".num")?.textContent === key);
  if (card) go(card.dataset.name);
}
const LEADER_ACTIONS = {
  s: () => setSideHidden(!document.body.classList.contains("side-hidden")),
  f: () => view.actions()?.toggleSplit?.(),
  c: () => view.actions()?.toggleDock?.(),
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
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") reloadAll();
});

function setQueueCounts(counts) {
  if (JSON.stringify(counts) === JSON.stringify(state.queueCounts)) return;
  state.queueCounts = counts;
  sidebar.drawQueueBadge();
}

let reloadTimer = 0;
const reloadSoon = () => {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(reloadAll, 1000);
};
window.addEventListener("message", (e) => {
  if (e.origin === `http://127.0.0.1:${config.artifactPort}` && e.data && e.data.type === "bdev-prs-changed") reloadSoon();
});
onEvent((event) => {
  if (event.kind === "queue") setQueueCounts(event.counts || {});
  else if (event.kind === "meta" || event.kind === "board") reloadSoon();
  else if (event.kind === "state" && event.name) {
    const name = nameOfEvent(event);
    for (const [set, on] of [[state.working, event.state.working], [state.alive, event.state.alive]]) {
      if (on) set.add(name); else set.delete(name);
    }
    sidebar.markWorking();
    if (event.state.permissions && event.state.permissions.length) state.permissions.set(name, event.state.permissions);
    else state.permissions.delete(name);
    view.permissionsChanged(name);
  }
});

async function pollStatus() {
  try {
    await loadStatus();
    sidebar.markWorking();
  } catch {}
}
setInterval(pollStatus, 15000);

main.replaceChildren(el("p", { className: "placeholder", textContent: "読み込み中" }));
await loadAll();
sidebar.draw();
await renderMain();
