import { api, config, nameOfEvent, onEvent } from "../api.js";
import { toggleTerminal } from "../shell.js";
import { el } from "../dom.js";
import { createGrip } from "./grip.js";
import { loadAll, loadStatus, state } from "./model.js";
import { createSidebar } from "./sidebar.js";
import { adoptNewWorks, markRead, readAt, watchReads } from "./unread.js";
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

side.after(createGrip({
  id: "side-grip",
  drag: (x) => setSideWidth(x - side.getBoundingClientRect().left),
  done: () => { try { localStorage.setItem(WIDTH_KEY, String(Math.round(side.getBoundingClientRect().width))); } catch {} },
  reset: () => setSideWidth(null),
}));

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
const view = createWorkView(main, { openList: () => setDrawer(true) });
const sidebar = createSidebar(side, rail, {
  selected: selectedName,
  open: (name) => { focusInputNext = !narrow.matches; setDrawer(false); go(name); },
  reload: reloadAll,
  setSideHidden,
});

function settle() {
  adoptNewWorks();
  if (document.visibilityState === "visible" && !document.body.classList.contains("drawer")) markRead(selectedName());
}

async function reloadAll() {
  await loadAll();
  settle();
  sidebar.draw();
}

async function renderMain() {
  const wantFocus = focusInputNext;
  focusInputNext = false;
  const name = selectedName();
  document.body.classList.toggle("has-work", Boolean(name));
  if (!name) document.body.classList.remove("m-art");
  document.body.classList.remove("drawer");
  clearSwipe();
  noteSelection(name);
  sidebar.markSelected();
  const unreadFrom = name && state.lastReply.get(name) > readAt(name) ? readAt(name) : "";
  markRead(name);
  await view.render(name, wantFocus, unreadFrom);
  sidebar.markWorking();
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
const SWIPE_MIN = 70;
// 画面の左端は Safari の「戻る」が使う
const SWIPE_EDGE = 24;
const SWIPE_SLOP = 10;
const SETTLE_MS = 180;
const narrow = window.matchMedia("(max-width: 720px)");
function scrollsSideways(node) {
  for (let n = node; n && n !== main; n = n.parentElement) {
    if (n.scrollWidth > n.clientWidth && ["auto", "scroll"].includes(getComputedStyle(n).overflowX)) return true;
  }
  return false;
}
function setDrawer(open) {
  document.body.classList.toggle("drawer", open);
  if (open) document.activeElement?.blur();
  else {
    settle();
    sidebar.markWorking();
  }
}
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
function dragChatFromArtifact({ phase, dx, quick }) {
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
  const flick = quick && artifactShift > SWIPE_MIN;
  settleTabs(true, phase === "end" && (flick || artifactShift > main.clientWidth * 0.35));
}
// 一覧を開いている間、会話は右端にこの幅だけ残る。mobile.css の --peek と同じ値
const PEEK = 56;
document.addEventListener("touchstart", (e) => {
  if (!narrow.matches || !selectedName() || e.touches.length !== 1 || main.querySelector(".cols.tabbing")) return;
  const drawer = document.body.classList.contains("drawer");
  if (!drawer && !main.contains(e.target)) return;
  const from = e.touches[0];
  if (from.clientX < SWIPE_EDGE || !window.getSelection().isCollapsed || scrollsSideways(e.target)) return;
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
      if (Math.abs(dx) < SWIPE_SLOP && Math.abs(dy) < SWIPE_SLOP) return;
      if (ev.touches.length !== 1 || Math.abs(dx) < Math.abs(dy) * 1.5) return stop();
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
    const opened = main.clientWidth - PEEK;
    const x = mode === "open" ? dx : opened + dx;
    main.style.transform = `translateX(${Math.min(opened, Math.max(0, x))}px)`;
  };
  const finish = (cancelled, at) => {
    stop();
    if (!mode) return;
    const toward = mode === "close" || (mode === "tab" && !art) ? -dx : dx;
    const flick = at - startedAt < 300 && toward > SWIPE_MIN;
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
let statusTimer = 0;
const statusSoon = () => {
  clearTimeout(statusTimer);
  statusTimer = setTimeout(pollStatus, 500);
};
window.addEventListener("message", (e) => {
  if (e.origin !== `http://${location.hostname}:${config.artifactPort}` || !e.data) return;
  if (e.data.type === "bdev-prs-changed") reloadSoon();
  else if (e.data.type === "bdev-swipe-back" && narrow.matches && document.body.classList.contains("m-art")) dragChatFromArtifact(e.data);
});
onEvent((event) => {
  if (event.kind === "queue") setQueueCounts(event.counts || {});
  else if (event.kind === "meta" || event.kind === "board") reloadSoon();
  else if (event.kind === "comments" && event.name) statusSoon();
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
    settle();
    sidebar.markWorking();
  } catch {}
}
setInterval(pollStatus, 15000);
watchReads(() => sidebar.markWorking());

main.replaceChildren(el("p", { className: "placeholder", textContent: "読み込み中" }));
await loadAll();
adoptNewWorks();
sidebar.draw();
await renderMain();
