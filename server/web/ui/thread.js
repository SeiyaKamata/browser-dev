import { el } from "./dom.js";
import { linkify, renderMarkdown } from "./markdown.js";
import { speakButton } from "./speak.js";

const USER_STATUSES = new Set(["open", "answered", "cancelled"]);

const pad = (n) => String(n).padStart(2, "0");

export function formatTime(iso, now = new Date()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (d.toDateString() === now.toDateString()) return hm;
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
  return `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}

const COPY_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/></svg>';
const CHECK_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

// navigator.clipboard は HTTPS か localhost でしか使えない
async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const area = el("textarea", { value: text, readOnly: true });
  area.style.cssText = "position: fixed; top: 0; left: 0; opacity: 0;";
  document.body.append(area);
  area.select();
  area.setSelectionRange(0, text.length);
  const copied = document.execCommand("copy");
  area.remove();
  if (!copied) throw new Error("このブラウザではコピーできません");
}

function copyButton(text) {
  const button = el("button", { className: "msgcopy", type: "button", title: "コピーする", ariaLabel: "コピーする" });
  button.innerHTML = COPY_ICON;
  button.addEventListener("click", async () => {
    try {
      await copyText(text);
    } catch (e) {
      alert(`コピーできませんでした: ${e.message}`);
      return;
    }
    button.innerHTML = CHECK_ICON;
    setTimeout(() => { button.innerHTML = COPY_ICON; }, 1500);
  });
  return button;
}

function rewindButton(m, store) {
  const button = el("button", { className: "msgcopy msgrewind", type: "button", title: "このメッセージの前まで戻す", ariaLabel: "ここまで戻す" });
  button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>';
  button.addEventListener("click", () => store.onRewind(m));
  return button;
}

function actRow(m, latest, claude, button, extra) {
  const text = formatTime(m.created);
  const children = [copyButton(m.text), claude && speakButton(m), text && el("time", { className: "mtime", dateTime: m.created, textContent: text }), extra, button].filter(Boolean);
  return el("div", { className: ["msgact", claude && "claude", latest && "latest"].filter(Boolean).join(" ") }, children);
}

export function messageNode(m, store, latest = false) {
  const by = m.by ? ` by-${m.by}` : "";
  if (!USER_STATUSES.has(m.status)) {
    const node = el("div", { className: `msg claude md hasact${by}`, tabIndex: 0 }, renderMarkdown(m.text));
    return el("div", { className: "mrow" }, [node, actRow(m, latest, true)]);
  }
  const cancelled = m.status === "cancelled";
  const processing = !cancelled && store.processing.has(m.created);
  const queued = !cancelled && !processing && store.queued.has(m.created);
  const classes = ["msg", "hasact", cancelled && "cancelled", processing && "processing", queued && "queued"];
  const node = el("div", { className: classes.filter(Boolean).join(" ") + by, tabIndex: 0 }, [el("div", { className: "mtext" }, linkify(m.text))]);
  let button = null;
  let sendNowButton = null;
  if (queued && store.canSendNow(m)) {
    const now = el("button", { className: "msgcancel msgnow", type: "button", title: "処理中の作業に、いま割り込ませる", ariaLabel: "今すぐ送信" });
    now.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
    now.addEventListener("click", async () => {
      now.disabled = true;
      try {
        await store.sendNow(m.created);
      } catch (e) {
        alert(`送信できませんでした: ${e.message}`);
        now.disabled = false;
      }
    });
    sendNowButton = now;
  }
  if (queued) {
    button = el("button", { className: "msgcancel", type: "button", title: "このコメントだけを取り消す", ariaLabel: "取り消す" });
    button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>';
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await store.cancel(m.created);
      } catch (e) {
        alert(`取り消せませんでした: ${e.message}`);
        button.disabled = false;
      }
    });
  }
  const row = actRow(m, false, false, button, sendNowButton);
  if (m.rewindable && store.onRewind && !store.working) row.append(rewindButton(m, store));
  return el("div", { className: "mrow" }, [node, row]);
}

function groupByPrompt(list) {
  const created = new Set(list.filter((m) => USER_STATUSES.has(m.status)).map((m) => m.created));
  const answers = new Map();
  for (const m of list) {
    if (USER_STATUSES.has(m.status) || !created.has(m.to)) continue;
    answers.set(m.to, [...(answers.get(m.to) || []), m]);
  }
  const placed = new Set([...answers.values()].flat());
  return list.filter((m) => !placed.has(m)).flatMap((m) => [m, ...(answers.get(m.created) || [])]);
}

// 未読の区切り線は、件数を超えても表示に含める
export function firstShown(list, unreadFrom, limit) {
  const ordered = groupByPrompt(list);
  const start = Math.max(0, ordered.length - limit);
  const unread = unreadFrom ? ordered.findIndex((m) => !USER_STATUSES.has(m.status) && m.created > unreadFrom) : -1;
  return unread < 0 ? start : Math.min(start, unread);
}

export const renderThread = (list, store, working = null, unreadFrom = "", extras = [], from = 0) => {
  const ordered = groupByPrompt(list);
  const lastClaude = ordered.findLastIndex((m) => !USER_STATUSES.has(m.status));
  const nodes = [];
  const since = from > 0 && ordered[from] ? Date.parse(ordered[from].created) : -Infinity;
  const inline = extras.filter((x) => !x.pending && x.at >= since);
  let nextExtra = 0;
  let placed = false;
  const lastProcessing = ordered.findLast((m) => USER_STATUSES.has(m.status) && store.processing.has(m.created))?.created;
  let lineDrawn = false;
  ordered.forEach((m, i) => {
    if (i < from) return;
    const at = Date.parse(m.created);
    while (nextExtra < inline.length && inline[nextExtra].at <= at) nodes.push(inline[nextExtra++].node);
    if (unreadFrom && !lineDrawn && !USER_STATUSES.has(m.status) && m.created > unreadFrom) {
      nodes.push(el("div", { className: "unreadline", role: "separator" }, [el("span", { textContent: "ここから未読" })]));
      lineDrawn = true;
    }
    nodes.push(messageNode(m, store, i === lastClaude));
    const next = ordered[i + 1];
    const endOfGroup = !next || USER_STATUSES.has(next.status);
    if (working && !placed && endOfGroup && promptOf(ordered, i) === lastProcessing) {
      nodes.push(working);
      placed = true;
    }
  });
  while (nextExtra < inline.length) nodes.push(inline[nextExtra++].node);
  nodes.push(...extras.filter((x) => x.pending).map((x) => x.node));
  if (working && !placed) nodes.push(working);
  return nodes;
};

const promptOf = (ordered, index) => {
  for (let i = index; i >= 0; i -= 1) if (USER_STATUSES.has(ordered[i].status)) return ordered[i].created;
  return null;
};

export const hasActive = (list, store) => list.some((m) => m.status === "open" && (store.processing.has(m.created) || store.queued.has(m.created)));

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

let progressOpen = false;
const expandedTools = new Set();

const toolKey = (e) => `${e.text}\u0000${e.detail}`;

const progressLog = (entries) => el("div", { className: "wlog" }, entries.map((e) => {
  if (e.kind === "text") return el("div", { className: "wtext", textContent: e.text });
  const command = e.text === "Bash" ? `$ ${e.detail}` : `${e.text} ${e.detail}`.trim();
  const node = el("div", { className: `wtool${expandedTools.has(toolKey(e)) ? " expanded" : ""}` }, [
    el("div", { className: "wtoolhead", textContent: e.title || command }),
    ...(e.title ? [el("div", { className: "wtoolbody", textContent: command })] : []),
  ]);
  node.addEventListener("click", () => {
    node.classList.toggle("expanded");
    if (node.classList.contains("expanded")) expandedTools.add(toolKey(e));
    else expandedTools.delete(toolKey(e));
  });
  return node;
}));

const progressHeadline = (entries) => {
  const said = [...entries].reverse().find((e) => e.kind === "text" || e.title);
  if (said) return (said.kind === "text" ? said.text : said.title).split("\n")[0];
  const last = entries[entries.length - 1];
  return `${last.text} ${last.detail}`.trim();
};

export function workingNode(store) {
  if (!store.working) return null;
  const { agents, commands, since, progress } = store.activity;
  const waiting = since > 0;
  const background = [agents && `エージェント ${agents}`, commands && `コマンド ${commands}`].filter(Boolean).join("、");
  const label = waiting ? "考えています" : `裏で作業しています${background ? ` (${background})` : ""}`;
  const node = el("div", { className: "working", role: "status" }, [
    el("span", { className: "dots" }, [el("i"), el("i"), el("i")]),
    el("span", { className: "wlabel", textContent: label }),
  ]);
  if (waiting) {
    const time = el("span", { className: "wtime", textContent: clock(Date.now() / 1000 - since) });
    time.dataset.since = String(since);
    node.append(time);
  }
  if (waiting && progress.length) {
    const latest = el("span", { className: "wprog", textContent: progressHeadline(progress), title: "押すと、直近の経過を開きます" });
    const drawLog = () => {
      node.classList.toggle("open", progressOpen);
      node.querySelector(".wlog")?.remove();
      if (progressOpen) node.append(progressLog(progress));
    };
    latest.addEventListener("click", () => {
      progressOpen = !progressOpen;
      drawLog();
      const log = node.closest(".log");
      if (log) log.scrollTop = log.scrollHeight;
    });
    node.append(latest);
    drawLog();
  }
  return node;
}

export function tickWorking(root) {
  root.querySelectorAll(".wtime").forEach((n) => { n.textContent = clock(Math.max(0, Date.now() / 1000 - Number(n.dataset.since))); });
}

export const pendingNodes = (texts) => texts.map((t) => el("div", { className: "msg pending" }, linkify(t)));
