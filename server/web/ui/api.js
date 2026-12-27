const credentials = "same-origin";
const enc = encodeURIComponent;

export const config = await (await fetch("/api/config", { credentials, cache: "no-store" })).json();
export const ROOT = "__root";
export const CHAT = { file: "index.html", quote: "会話" };

const rootName = config.workRoot.split("/").pop();
export const artifactBase = `http://${location.hostname}:${config.artifactPort}/_work`;

async function call(method, path, body) {
  const init = { method, credentials, cache: "no-store" };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch {}
  if (!res.ok) throw new Error((data && data.error) || `HTTP ${res.status}`);
  return data;
}

const work = (name) => `/api/works/${enc(name)}`;

export const api = {
  overview: (light) => call("GET", `/api/overview${light ? "?light=1" : ""}`),
  work: (name) => call("GET", work(name)),
  comments: async (name) => (await call("GET", `${work(name)}/comments`)).comments,
  addComment: (name, entry) => call("POST", `${work(name)}/comments`, entry),
  permission: (name, id, allow) => call("POST", `${work(name)}/permission`, { id, allow }),
  cancel: (name, created) => call("POST", `${work(name)}/cancel`, { created }),
  rewind: (name, created, files) => call("POST", `${work(name)}/rewind`, { created, files }),
  sendNow: (name, created) => call("POST", `${work(name)}/send-now`, { created }),
  model: (name) => call("GET", `${work(name)}/model`),
  setTitle: (name, title) => call("POST", `${work(name)}/title`, { title }),
  setModel: (name, value) => call("POST", `${work(name)}/model`, value),
  attach: (name, ext, data) => call("POST", `${work(name)}/attach`, { ext, data }),
  newWork: (title) => call("POST", "/api/works/new", { title }),
  setBoard: (board) => call("POST", "/api/board", board),
  skills: async () => (await call("GET", "/api/skills")).skills || [],
  queue: async () => (await call("GET", "/api/queue")).items,
  queueHistory: async (limit) => (await call("GET", `/api/queue/history?limit=${limit}`)).items,
  queueLog: (id) => call("GET", `/api/queue/log?id=${enc(id)}`),
  queueRun: (id, sha) => call("POST", "/api/queue/run", { id, sha }),
  queueReject: (id, sha, reason) => call("POST", "/api/queue/reject", { id, sha, reason }),
  queuePty: (id, sha, cols, rows) => call("POST", "/api/queue/run-pty", { id, sha, cols, rows }),
  ptyInput: (sid, data) => call("POST", `/api/pty/${enc(sid)}/input`, { data }),
  ptyResize: (sid, cols, rows) => call("POST", `/api/pty/${enc(sid)}/resize`, { cols, rows }),
  ptyKill: (sid) => call("POST", `/api/pty/${enc(sid)}/kill`, {}),
};

export const nameOfEvent = (event) => (event.name === rootName ? ROOT : event.name);

const listeners = new Set();
let source = null;
export function onEvent(fn) {
  listeners.add(fn);
  if (!source && window.EventSource) {
    source = new EventSource("/api/events");
    source.onmessage = (m) => {
      let event;
      try { event = JSON.parse(m.data); } catch { return; }
      listeners.forEach((l) => l(event));
    };
  }
  return () => listeners.delete(fn);
}

export const timelineUrl = (name) => `${artifactBase}/${enc(name)}/work-index-timeline.html`;
export function urlOfPath(abs) {
  if (typeof abs !== "string" || !abs.startsWith("/")) return abs;
  if (abs !== config.workRoot && !abs.startsWith(config.workRoot + "/")) return abs;
  return artifactBase + abs.slice(config.workRoot.length).split("/").map(enc).join("/");
}
