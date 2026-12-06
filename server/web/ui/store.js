import { api, nameOfEvent, onEvent } from "./api.js";

const sameSet = (a, b) => a.size === b.size && [...a].every((x) => b.has(x));

export function createStore(ctx) {
  let comments = [];
  let snapshot = "";
  let working = false;
  let processing = new Set();
  let queued = new Set();
  let timer = 0;
  let unsubscribe = () => {};
  const subscribers = new Set();
  const notify = () => subscribers.forEach((fn) => fn());

  function applyState(state) {
    const nextWorking = Boolean(state && state.working);
    const nextProcessing = new Set((state && state.processing) || []);
    const nextQueued = new Set((state && state.queued) || []);
    if (nextWorking === working && sameSet(nextProcessing, processing) && sameSet(nextQueued, queued)) return;
    working = nextWorking;
    processing = nextProcessing;
    queued = nextQueued;
    notify();
  }

  async function refresh() {
    try {
      const [next, detail] = await Promise.all([api.comments(ctx.work), api.work(ctx.work)]);
      applyState(detail.state);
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
    subscribe(fn) { subscribers.add(fn); return () => subscribers.delete(fn); },
    refresh,
    async add(entry) {
      await api.addComment(ctx.work, entry);
      await refresh();
    },
    cancel: (created) => api.cancel(ctx.work, created),
    async start() {
      await refresh();
      unsubscribe = onEvent((event) => {
        if (nameOfEvent(event) !== ctx.work) return;
        if (event.kind === "comments") refresh();
        else if (event.kind === "state") applyState(event.state);
      });
      timer = setInterval(refresh, 15000);
    },
    stop() {
      clearInterval(timer);
      unsubscribe();
      subscribers.clear();
    },
  };
}
