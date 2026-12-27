import { api, onEvent } from "../api.js";
import { el } from "../dom.js";

document.head.append(el("link", { rel: "stylesheet", href: new URL("./autopilot.css", import.meta.url).href }));

function ask(last) {
  return new Promise((resolve) => {
    const goal = el("textarea", { className: "k-input", rows: 3, required: true, value: last.goal, placeholder: "目的" });
    const doneWhen = el("textarea", { className: "k-input", rows: 2, value: last.done_when, placeholder: "どうなったら達成か" });
    const limit = el("input", { className: "k-input", type: "number", min: 1, max: 100, required: true, value: last.limit });
    const cancel = el("button", { className: "k-btn", type: "button", textContent: "やめる" });
    const form = el("form", {}, [
      el("h3", { textContent: "自動走行を始める" }),
      goal,
      doneWhen,
      el("label", {}, ["指示を送る回数の上限", limit]),
      el("div", { className: "dlgbtns" }, [cancel, el("button", { type: "submit", className: "k-btn primary", textContent: "始める" })]),
    ]);
    const dlg = el("dialog", { className: "newwork autodlg" }, [form]);
    const close = (value) => { dlg.remove(); resolve(value); };
    cancel.addEventListener("click", () => close(null));
    dlg.addEventListener("cancel", () => close(null));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (goal.value.trim()) close({ goal: goal.value, done_when: doneWhen.value, limit: Number(limit.value) });
    });
    document.body.append(dlg);
    dlg.showModal();
    goal.focus();
  });
}

// 自動走行の入り切りのボタンと、動いている間の表示
export function createAutopilot(name) {
  const path = `/api/works/${encodeURIComponent(name)}/autopilot`;
  const button = el("button", { type: "button", className: "autobtn", textContent: "自動走行" });
  const row = el("button", { type: "button", className: "mrow", textContent: "自動走行" });
  const label = el("span");
  const halt = el("button", { type: "button", className: "k-btn", textContent: "止める" });
  const bar = el("div", { className: "autobar", hidden: true }, [label, halt]);
  let now = { on: false, goal: "", done_when: "", limit: 10 };

  const show = (next) => {
    now = next;
    // 表示が増えると会話の欄が縮むので、末尾を読んでいたときは末尾のままにする
    const log = bar.closest(".chatcol")?.querySelector(".log");
    const atEnd = log && log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
    bar.hidden = !now.on;
    label.textContent = `自動走行中 ${now.count} / ${now.limit}${now.thinking ? "　進行役が考えています" : ""}`;
    if (atEnd) log.scrollTop = log.scrollHeight;
    button.classList.toggle("on", now.on);
    row.textContent = now.on ? "自動走行を止める" : "自動走行";
  };
  const call = async (body) => {
    const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    show(data);
  };
  const run = async (body) => {
    try {
      await call(body);
    } catch (e) {
      alert(`自動走行を切り替えられませんでした: ${e.message}`);
    }
  };
  const toggle = async () => {
    if (now.on) return run({ action: "stop" });
    const input = await ask(now);
    if (input) await run({ action: "start", ...input });
  };
  button.addEventListener("click", toggle);
  row.addEventListener("click", () => {
    row.closest(".msheet").hidden = true;
    toggle();
  });
  halt.addEventListener("click", () => run({ action: "stop" }));
  const unsubscribe = onEvent((event) => {
    if (event.kind === "autopilot" && event.name === name) call().catch(() => {});
  });
  call().catch(() => {});
  return { button, row, bar, stop: unsubscribe };
}
