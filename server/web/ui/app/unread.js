import { state } from "./model.js";

const KEY = "bdev-reads";

let reads = {};
try { reads = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch {}

const save = () => {
  try { localStorage.setItem(KEY, JSON.stringify(reads)); } catch {}
};

export function adoptNewWorks() {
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
