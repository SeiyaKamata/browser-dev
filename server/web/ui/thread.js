import { el } from "./dom.js";
import { linkify, renderMarkdown } from "./markdown.js";

const USER_STATUSES = new Set(["open", "answered", "cancelled"]);

export function messageNode(m, store) {
  if (!USER_STATUSES.has(m.status)) return el("div", { className: "msg claude md" }, renderMarkdown(m.text));
  const cancelled = m.status === "cancelled";
  const processing = !cancelled && store.processing.has(m.created);
  const queued = !cancelled && !processing && store.queued.has(m.created);
  const classes = ["msg", cancelled && "cancelled", processing && "processing", queued && "queued"];
  const node = el("div", { className: classes.filter(Boolean).join(" ") }, [el("div", { className: "mtext" }, linkify(m.text))]);
  if (queued) {
    const button = el("button", { className: "msgcancel", type: "button", title: "このコメントだけを取り消す", ariaLabel: "取り消す" });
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
    node.classList.add("hasact");
    return [node, el("div", { className: "msgact" }, [button])];
  }
  return node;
}

export const renderThread = (list, store) => list.flatMap((m) => messageNode(m, store));

export const hasActive = (list, store) => list.some((m) => m.status === "open" && (store.processing.has(m.created) || store.queued.has(m.created)));

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

export function workingNode(store) {
  if (!store.working) return null;
  const { agents, commands, since } = store.activity;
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
  return node;
}

export function tickWorking(root) {
  root.querySelectorAll(".wtime").forEach((n) => { n.textContent = clock(Math.max(0, Date.now() / 1000 - Number(n.dataset.since))); });
}

export const pendingNodes = (texts) => texts.map((t) => el("div", { className: "msg pending" }, linkify(t)));
