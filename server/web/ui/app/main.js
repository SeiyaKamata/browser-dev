import { api, config, nameOfEvent, onEvent } from "../api.js";
import { el } from "../dom.js";
import { narrow } from "../viewport.js";
import { createSideGrip, setSideHidden } from "./layout.js";
import { loadAll, loadStatus, state } from "./model.js";
import { createShortcuts } from "./shortcuts.js";
import { createSidebar } from "./sidebar.js";
import { createSwipe } from "./swipe.js";
import { adoptNewWorks, markRead, readAt, watchReads } from "./unread.js";
import { createWorkView } from "./workview.js";
import { followKeyboard } from "./keyboard.js";

const side = document.getElementById("side");
const rail = document.getElementById("rail");
const main = document.getElementById("main");

const selectedName = () => decodeURIComponent(location.hash.replace(/^#\/?/, ""));
const go = (name) => { location.hash = `#/${encodeURIComponent(name)}`; };

let focusInputNext = false;
const view = createWorkView(main, { openList: () => setDrawer(true) });
const sidebar = createSidebar(side, rail, {
  selected: selectedName,
  open: (name) => { focusInputNext = !narrow.matches; setDrawer(false); go(name); },
  reload: reloadAll,
  setSideHidden,
});
createSideGrip(side);
followKeyboard();
const shortcuts = createShortcuts({ selected: selectedName, go, view });
const swipe = createSwipe({ main, view, selected: selectedName, setDrawer });

function settle() {
  adoptNewWorks();
  if (document.visibilityState === "visible" && !document.body.classList.contains("drawer")) markRead(selectedName());
}

function setDrawer(open) {
  document.body.classList.toggle("drawer", open);
  if (open) document.activeElement?.blur();
  else {
    settle();
    sidebar.markWorking();
  }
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
  swipe.clear();
  shortcuts.noteSelection(name);
  sidebar.markSelected();
  const unreadFrom = name && state.lastReply.get(name) > readAt(name) ? readAt(name) : "";
  markRead(name);
  await view.render(name, wantFocus, unreadFrom);
  sidebar.markWorking();
  sidebar.drawQueueBadge();
}

window.addEventListener("hashchange", renderMain);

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
  else if (e.data.type === "bdev-swipe-back" && narrow.matches && document.body.classList.contains("m-art")) swipe.dragFromArtifact(e.data);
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
