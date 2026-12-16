import { state } from "./model.js";

const KEY = "bdev-reads";

const stored = () => {
  try { return JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch { return {}; }
};

let reads = stored();

const absorb = () => {
  for (const [name, at] of Object.entries(stored())) if (at > (reads[name] || "")) reads[name] = at;
};

const save = () => {
  absorb();
  try { localStorage.setItem(KEY, JSON.stringify(reads)); } catch {}
};

export function watchReads(cb) {
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    absorb();
    cb();
  });
}

export function adoptNewWorks() {
  absorb();
  const now = new Date().toISOString();
  let changed = false;
  for (const name of state.lastReply.keys()) {
    if (reads[name]) continue;
    reads[name] = now;
    changed = true;
  }
  if (changed) save();
}

export const readAt = (name) => reads[name] || "";

export function isUnread(name) {
  const last = state.lastReply.get(name);
  return Boolean(last) && !state.working.has(name) && last > readAt(name);
}

export function markRead(name) {
  if (!name) return;
  reads[name] = new Date().toISOString();
  save();
}
