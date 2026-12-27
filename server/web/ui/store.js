import { api, nameOfEvent, onEvent } from "./api.js";

const sameSet = (a, b) => a.size === b.size && [...a].every((x) => b.has(x));

export function createStore(ctx) {
  let comments = [];
  let snapshot = "";
  let working = false;
  let processing = new Set();
  let queued = new Set();
  let injectThread = null;
  let activity = { agents: 0, commands: 0, since: 0, progress: [], tokens: 0, window: 0 };
  let timer = 0;
  let unsubscribe = () => {};
  let stopped = false;
  const subscribers = new Set();
  const notify = () => subscribers.forEach((fn) => fn());

  function applyState(state) {
    const nextWorking = Boolean(state && state.working);
    const nextProcessing = new Set((state && state.processing) || []);
    const nextQueued = new Set((state && state.queued) || []);
    const nextInject = (state && state.inject_thread) || null;
    const nextActivity = { agents: (state && state.agents) || 0, commands: (state && state.commands) || 0, since: (state && state.since) || 0, progress: (state && state.progress) || [], tokens: (state && state.ctx && state.ctx.tokens) || activity.tokens, window: (state && state.ctx && state.ctx.window) || activity.window };
    const sameActivity = Object.keys(nextActivity).every((k) => JSON.stringify(nextActivity[k]) === JSON.stringify(activity[k]));
    if (nextWorking === working && sameSet(nextProcessing, processing) && sameSet(nextQueued, queued) && JSON.stringify(nextInject) === JSON.stringify(injectThread) && sameActivity) return;
    activity = nextActivity;
    working = nextWorking;
    processing = nextProcessing;
    queued = nextQueued;
    injectThread = nextInject;
    notify();
  }

  async function refresh() {
    try {
      const [next, detail] = await Promise.all([api.comments(ctx.work), api.work(ctx.work)]);
      applyState({ ...detail.state, ctx: detail.ctx });
      const json = JSON.stringify(next);
      if (json === snapshot) return;
      snapshot = json;
      comments = next;
      notify();
    } catch {}
  }

  return {
    get comments() { return comments; },
    get working() { return working; },
    get processing() { return processing; },
    get queued() { return queued; },
    canSendNow: (m) => Boolean(injectThread) && injectThread[0] === m.file && injectThread[1] === m.quote,
    get activity() { return activity; },
    subscribe(fn) { subscribers.add(fn); return () => subscribers.delete(fn); },
    refresh,
    async add(entry) {
      await api.addComment(ctx.work, entry);
      await refresh();
    },
    cancel: (created) => api.cancel(ctx.work, created),
    sendNow: (created) => api.sendNow(ctx.work, created),
    rewind: (created, files) => api.rewind(ctx.work, created, files),
    async start() {
      await refresh();
      // 最初の読み込み中に stop されたら、後から購読やタイマーを始めない
      if (stopped) return;
      unsubscribe = onEvent((event) => {
        if (nameOfEvent(event) !== ctx.work) return;
        if (event.kind === "comments") refresh();
        else if (event.kind === "state") applyState(event.state);
      });
      timer = setInterval(refresh, 15000);
    },
    stop() {
      stopped = true;
      clearInterval(timer);
      unsubscribe();
      subscribers.clear();
    },
  };
}
