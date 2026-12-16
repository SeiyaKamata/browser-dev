import { api, onEvent } from "../api.js";
import { el } from "../dom.js";
import { formatTime } from "../thread.js";

const LABEL = { pending: "コマンドの実行を求めています", running: "実行中", ok: "成功", failed: "失敗", terminal: "端末で実行", unknown: "不明" };
const HISTORY_LIMIT = 300;
const TERM_ROWS_PX = 260;

const tokenOf = (item) => {
  const origin = item.origin || item.pane || "";
  const found = /^(.*) \((.+)\)$/.exec(origin);
  return found ? found[2] : origin;
};

const stampOf = (id) => {
  const m = /^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})/.exec(id);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]).getTime() : 0;
};

const bytes = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));

let termReady = null;
const loadTerm = () => {
  termReady ||= new Promise((ok, ng) => {
    if (window.MiniTerm) { ok(); return; }
    const script = el("script", { src: "/miniterm.js" });
    script.onload = ok;
    script.onerror = () => { termReady = null; ng(new Error("端末の部品を読み込めませんでした")); };
    document.head.append(script);
  });
  return termReady;
};

const firstLine = (body) => (body || "").trim().split("\n")[0];

function createCard(ctx, id) {
  let item = null;
  let open = false;
  let live = null;
  let logTimer = 0;
  let busy = false;

  const label = el("span", { className: "rlabel" });
  const time = el("span", { className: "rtime" });
  const summary = el("span", { className: "rsum" });
  const head = el("div", { className: "rhead" }, [label, summary, time]);
  const body = el("pre", { className: "rbody" });
  const note = el("div", { className: "rnote", hidden: true });
  const termHost = el("div", { className: "rterm", hidden: true });
  const logBox = el("pre", { className: "rlog", hidden: true });
  const pty = el("button", { type: "button", className: "rbtn primary", textContent: "端末で実行", title: "この画面の端末で実行します。対話が要るコマンドも動きます" });
  const run = el("button", { type: "button", className: "rbtn", textContent: "実行して通知", title: "裏で実行して、終わったら依頼元の claude に結果を通知します" });
  const rej = el("button", { type: "button", className: "rbtn danger", textContent: "拒否", title: "理由を添えて拒否します" });
  const kill = el("button", { type: "button", className: "rbtn danger", textContent: "終了させる", hidden: true });
  const full = el("button", { type: "button", className: "rbtn rfull", textContent: "全画面", hidden: true });
  const btns = el("div", { className: "rbtns" }, [pty, run, rej, kill, full]);
  const reason = el("input", { type: "text", placeholder: "理由 (任意)。依頼元の claude に届きます", maxLength: 500 });
  const reasonOk = el("button", { type: "button", className: "rbtn danger", textContent: "拒否する" });
  const reasonCancel = el("button", { type: "button", className: "rbtn", textContent: "やめる" });
  const reasonRow = el("div", { className: "rreason", hidden: true }, [reason, reasonOk, reasonCancel]);
  const node = el("div", { className: "reqcard" }, [head, body, note, btns, reasonRow, termHost, logBox]);
  node.dataset.id = id;
  const watcher = new ResizeObserver(() => ctx.resized());
  watcher.observe(node);

  const warn = (text) => {
    note.hidden = false;
    note.textContent = text;
  };
  const fail = (e) => {
    note.hidden = false;
    note.textContent = `うまくいきませんでした。${e.message}。依頼の内容が変わったか、すでに処理された可能性があります`;
    busy = false;
    setButtons(false);
    ctx.reload();
  };
  const setButtons = (off) => [pty, run, rej, reasonOk, reasonCancel, reason].forEach((b) => { b.disabled = off; });

  async function pollLog() {
    clearTimeout(logTimer);
    if (!item || !item.has_log && item.state !== "running") return;
    try {
      const r = await api.queueLog(id);
      logBox.hidden = false;
      logBox.textContent = r.output + (r.truncated ? "\n(長いので末尾だけ)" : "");
    } catch {}
    if (item && item.state === "running") logTimer = setTimeout(pollLog, 2000);
  }

  async function startTerm() {
    if (busy) return;
    busy = true;
    open = true;
    setButtons(true);
    try {
      await loadTerm();
      termHost.hidden = false;
      termHost.style.height = `${TERM_ROWS_PX}px`;
      node.scrollIntoView({ block: "nearest" });
      const term = new window.MiniTerm(termHost);
      live = { term, sid: null, es: null, exited: false, chain: Promise.resolve() };
      const r = await api.queuePty(id, item.sha, term.cols, term.rows);
      live.sid = r.session;
      kill.hidden = false;
      full.hidden = false;
      live.es = new EventSource(`/api/pty/${encodeURIComponent(r.session)}/stream`);
      live.es.onmessage = (e) => term.write(bytes(e.data));
      live.es.addEventListener("exit", (e) => {
        live.es.close();
        live.exited = true;
        kill.hidden = true;
        full.hidden = true;
        setFull(false);
        term.write(`\r\n\x1b[2m[終了しました exit=${e.data}]\x1b[0m\r\n`);
        ctx.reload();
      });
      term.onData((d) => {
        if (live.exited) return;
        live.chain = live.chain.then(() => api.ptyInput(r.session, d)).catch((e) => warn(`入力を送れませんでした。${e.message}`));
      });
      term.onResize((size) => { if (!live.exited) api.ptyResize(r.session, size.cols, size.rows).catch((e) => warn(`画面の大きさを伝えられませんでした。${e.message}`)); });
      term.focus();
      ctx.reload();
    } catch (e) {
      if (live && live.term) live.term.dispose();
      live = null;
      termHost.hidden = true;
      termHost.textContent = "";
      fail(e);
    }
  }

  pty.addEventListener("click", startTerm);
  run.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    setButtons(true);
    try {
      await api.queueRun(id, item.sha);
      busy = false;
      open = true;
      ctx.reload();
    } catch (e) { fail(e); }
  });
  rej.addEventListener("click", () => { reasonRow.hidden = false; reason.focus(); });
  reasonCancel.addEventListener("click", () => { reasonRow.hidden = true; reason.value = ""; });
  reasonOk.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    setButtons(true);
    try {
      await api.queueReject(id, item.sha, reason.value.trim());
      ctx.reload();
    } catch (e) { fail(e); }
  });
  reason.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing) reasonOk.click();
    else if (e.key === "Escape") reasonCancel.click();
  });
  const setFull = (on) => {
    node.classList.toggle("full", on);
    full.textContent = on ? "全画面を閉じる" : "全画面";
    if (live) live.term.fit();
    if (on && live && !live.exited) live.term.focus();
  };
  full.addEventListener("click", () => setFull(!node.classList.contains("full")));
  kill.addEventListener("click", () => {
    if (!live || live.exited) return;
    kill.disabled = true;
    api.ptyKill(live.sid).catch((e) => { kill.disabled = false; warn(`終了させられませんでした。${e.message}`); });
  });
  head.addEventListener("click", () => {
    if (!item || item.state === "pending") return;
    open = !open;
    draw();
  });

  function draw() {
    const state = item.state;
    const pending = state === "pending";
    const running = state === "running" || (state === "terminal" && live && !live.exited);
    const collapsible = !pending;
    node.dataset.state = state;
    node.classList.toggle("collapsed", collapsible && !open && !running);
    const stateText = state === "terminal" && running ? "● 端末で実行中" : `${state === "running" ? "● " : ""}${LABEL[state] || state}`;
    label.textContent = state === "failed" && item.rc != null ? `${stateText} ${item.rc}` : stateText;
    summary.textContent = pending ? "" : firstLine(item.body);
    summary.title = pending ? "" : firstLine(item.body);
    time.textContent = formatTime(new Date(item.at).toISOString());
    body.textContent = item.body.trim();
    btns.hidden = !pending && !(live && !live.exited);
    [pty, run, rej].forEach((b) => { b.hidden = !pending; });
    if (!pending) reasonRow.hidden = true;
    if (!pending) busy = false;
    if (!pending && !live) termHost.hidden = true;
    const shown = pending || open || running;
    note.hidden = !(shown && state === "terminal" && !live);
    if (!note.hidden) note.textContent = "端末で実行しました。出力は残りません";
    logBox.hidden = !(shown && (item.has_log || state === "running"));
    if (shown && (item.has_log || state === "running") && !logTimer) pollLog();
    if (!shown) { clearTimeout(logTimer); logTimer = 0; }
  }

  return {
    id,
    node,
    get at() { return item ? item.at : 0; },
    get pending() { return Boolean(item) && item.state === "pending"; },
    get running() { return Boolean(item) && item.state === "running"; },
    update(next) {
      item = next;
      draw();
    },
    dispose() {
      watcher.disconnect();
      clearTimeout(logTimer);
      if (live) {
        if (live.es) live.es.close();
        if (live.term) live.term.dispose();
      }
    },
  };
}

export function createRequests(work, onChange, onResize) {
  const cards = new Map();
  let timer = 0;
  let loading = null;
  let stopped = false;
  const ctx = { reload: () => refresh(), resized: () => onResize() };
  const signature = () => [...cards.values()].map((c) => `${c.id}:${c.pending}:${c.at}`).sort().join();

  async function load() {
    const [pending, history] = await Promise.all([api.queue(), api.queueHistory(HISTORY_LIMIT)]);
    const items = new Map();
    for (const row of history) if (tokenOf(row) === work) items.set(row.id, { ...row, at: Date.parse(row.started) || stampOf(row.id) });
    for (const row of pending) if (tokenOf(row) === work) items.set(row.id, { ...row, state: "pending", at: stampOf(row.id) });
    return items;
  }

  async function refresh() {
    if (stopped) return;
    loading ||= load().finally(() => { loading = null; });
    let items;
    try { items = await loading; } catch { return; }
    if (stopped) return;
    const before = signature();
    for (const [id, card] of cards) {
      if (!items.has(id)) {
        card.dispose();
        cards.delete(id);
      }
    }
    for (const [id, item] of items) {
      let card = cards.get(id);
      if (!card) {
        card = createCard(ctx, id);
        cards.set(id, card);
      }
      card.update(item);
    }
    clearTimeout(timer);
    if ([...cards.values()].some((c) => c.running)) timer = setTimeout(refresh, 2000);
    if (signature() !== before) onChange();
  }

  const unsubscribe = onEvent((event) => { if (event.kind === "queue") refresh(); });
  const poll = setInterval(() => { if (document.visibilityState === "visible") refresh(); }, 30000);

  return {
    refresh,
    nodes() {
      return [...cards.values()]
        .sort((a, b) => a.at - b.at)
        .map((c) => ({ at: c.at, node: c.node, pending: c.pending }));
    },
    stop() {
      stopped = true;
      clearTimeout(timer);
      clearInterval(poll);
      unsubscribe();
      for (const card of cards.values()) card.dispose();
      cards.clear();
    },
  };
}
