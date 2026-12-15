import { api } from "../api.js";
import { toggleTerminal } from "../shell.js";
import { el } from "../dom.js";
import { GROUPS, effectiveColumn, moveCard, state } from "./model.js";

const ICON_EMOJIS = ["🦊", "🐼", "🐸", "🐧", "🦉", "🐙", "🐢", "🦄", "🐝", "🦋", "🍎", "🍋", "🍇", "🍑", "🥝", "🍒", "🌵", "🍄", "🌻", "⭐", "🔥", "🌈", "🚀", "🎲", "🐶", "🐱", "🐭", "🐹", "🐰", "🐻", "🐨", "🐯", "🦁", "🐮", "🐷", "🐵", "🐔", "🐤", "🦆", "🦅", "🦇", "🐺", "🐗", "🐴", "🐛", "🐌", "🐞", "🐜", "🦂", "🦀", "🦑", "🐠", "🐟", "🐬", "🐳", "🦈", "🐊", "🐅", "🐆", "🦓", "🦍", "🐘", "🦏", "🐪", "🐫", "🦒", "🐃", "🐄", "🐎", "🐖", "🐏", "🐑", "🐐", "🦌", "🐕", "🐩", "🐈", "🐓", "🦃", "🦚", "🦜", "🦢", "🐇", "🦔", "🌲", "🌳", "🌴", "🌸", "🌺", "🌼", "🍀", "🍁", "🍉", "🍊", "🍌", "🍍", "🍓", "🍅", "🥑", "🥕", "🌽", "🍞", "🧀", "🍩", "🍪", "🎂", "🍫", "🍿", "☕", "🍵", "⚽", "🏀", "🎾", "🎸", "🎹", "🎨", "🎯", "🎮", "🧩", "🔑", "💎", "🔔", "📌", "🔭", "🔬", "💡", "🧲", "🪁", "🎈", "🎁", "🛸", "⛵", "🚲", "🚂", "✈", "🚁", "🌙", "☀", "☁", "⚡", "❄", "🌊"];
const iconHash = (text) => [...text].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

function workIcon(name, repo) {
  const color = repo ? `hsl(${iconHash(repo) % 360} 60% 45%)` : "#94a3b8";
  const icon = el("span", { className: "ticon", textContent: ICON_EMOJIS[iconHash(name) % ICON_EMOJIS.length] });
  icon.style.background = color;
  return icon;
}

const percent = (v) => Math.round((Number(v) || 0) * 100);
const level = (ratio) => (ratio >= 0.9 ? "danger" : ratio >= 0.7 ? "warn" : "");

function untilReset(sec) {
  if (!sec) return "";
  const left = Math.max(0, sec * 1000 - Date.now());
  const h = Math.floor(left / 3600000);
  const m = Math.floor((left % 3600000) / 60000);
  return h >= 24 ? `${Math.floor(h / 24)} 日 ${h % 24} 時間` : h ? `${h} 時間 ${m} 分` : `${m} 分`;
}

function meter(name, window) {
  const known = Boolean(window);
  const ratio = known ? Math.min(1, Math.max(0, Number(window.utilization) || 0)) : 0;
  const fill = el("div", { className: "fill" });
  fill.style.width = known ? `${Math.max(2, percent(ratio))}%` : "0";
  return el("div", { className: `meter ${level(ratio)}` }, [
    el("div", { className: "mhead2" }, [
      el("span", { className: "mname", textContent: name }),
      el("span", { className: "mpct", textContent: known ? `${percent(ratio)}%` : "--%" }),
      el("span", { className: "mrest", textContent: known && window.resetsAt ? `あと ${untilReset(window.resetsAt)}` : "" }),
    ]),
    el("div", { className: "track" }, [fill]),
  ]);
}

const SVG_NS = "http://www.w3.org/2000/svg";
function svgIcon(...paths) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  for (const d of paths) {
    const node = document.createElementNS(SVG_NS, "path");
    node.setAttribute("d", d);
    svg.append(node);
  }
  return svg;
}
const EYE_ICON = ["M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z", "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"];
const TERM_ICON = ["M4 17l6-6-6-6", "M12 19h8"];

const RINGS = [["five_hour", "5時間", 17]];

function ringsNode() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 42 42");
  svg.classList.add("rings");
  for (const [key, , r] of RINGS) {
    for (const cls of ["track", "fill"]) {
      const c = document.createElementNS(SVG_NS, "circle");
      c.setAttribute("cx", "21");
      c.setAttribute("cy", "21");
      c.setAttribute("r", String(r));
      c.setAttribute("class", cls);
      c.dataset.key = key;
      c.dataset.r = String(r);
      svg.append(c);
    }
  }
  return svg;
}

const PLUS_ICON = ["M12 5v14", "M5 12h14"];

function askNewWork(onCreated) {
  const title = el("input", { type: "text", placeholder: "題名。例: PR1180のレビュー", maxLength: 35 });
  const error = el("p", { className: "dlgerr" });
  const cancel = el("button", { type: "button", textContent: "やめる" });
  const make = el("button", { type: "submit", className: "primary", textContent: "作る" });
  const form = el("form", { method: "dialog" }, [el("h3", { textContent: "新しい作業" }), title, error, el("div", { className: "dlgbtns" }, [cancel, make])]);
  const dlg = el("dialog", { className: "newwork" }, [form]);
  const close = () => { dlg.close(); dlg.remove(); };
  cancel.addEventListener("click", close);
  dlg.addEventListener("cancel", () => dlg.remove());
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (e.submitter !== make || !title.value.trim()) return;
    make.disabled = true;
    try {
      const res = await api.newWork(title.value);
      close();
      onCreated(res.name);
    } catch (err) {
      error.textContent = err.message;
      make.disabled = false;
    }
  });
  document.body.append(dlg);
  dlg.showModal();
  title.focus();
}

export function createSidebar(host, rail, actions) {
  let sideScroll = 0;
  let composing = false;

  function drawRings() {
    document.querySelectorAll(".rusage").forEach((box) => {
      const lines = [];
      box.querySelectorAll("circle.fill").forEach((c) => {
        const w = state.usage && state.usage[c.dataset.key];
        const ratio = w ? Math.min(1, Math.max(0, Number(w.utilization) || 0)) : 0;
        const len = 2 * Math.PI * Number(c.dataset.r);
        c.setAttribute("stroke-dasharray", `${len * ratio} ${len}`);
        c.setAttribute("class", `fill ${level(ratio)}`);
        const label = RINGS.find(([key]) => key === c.dataset.key)[1];
        lines.unshift(w ? `${label} ${percent(ratio)}%${w.resetsAt ? `　あと ${untilReset(w.resetsAt)}` : ""}` : `${label} --%`);
      });
      box.title = lines.join("\n");
      const num = box.querySelector(".rnum");
      const w = state.usage && state.usage.five_hour;
      if (num) num.textContent = w ? String(percent(Math.min(1, Math.max(0, Number(w.utilization) || 0)))) : "--";
    });
  }

  function drawUsage() {
    drawRings();
    const box = document.getElementById("usage");
    if (box) box.replaceChildren(meter("5時間", state.usage && state.usage.five_hour), meter("7日", state.usage && state.usage.seven_day));
  }

  function markWorking() {
    document.querySelectorAll(".rbtn[data-name]").forEach((btn) => {
      btn.classList.toggle("working", state.working.has(btn.dataset.name));
    });
    document.querySelectorAll(".card[data-name]").forEach((card) => {
      const name = card.dataset.name;
      card.classList.toggle("working", state.working.has(name));
      card.classList.toggle("alive", state.alive.has(name));
      const bar = card.querySelector(".ctxbar");
      const icon = card.querySelector(".ticon");
      const info = state.ctx.get(name);
      if (bar) {
        bar.className = `ctxbar ${info ? level(info.ratio) : ""}`;
        bar.firstChild.style.width = info ? `${Math.max(2, Math.min(100, percent(info.ratio)))}%` : "0";
      }
      if (icon) icon.title = info ? `文脈 ${percent(info.ratio)}%　${Math.round(info.tokens / 1000).toLocaleString()}k / ${Math.round(info.window / 1000).toLocaleString()}k トークン` : "";
    });
    drawUsage();
  }

  function markSelected() {
    const name = actions.selected();
    document.querySelectorAll(".card[data-name], .rbtn[data-name]").forEach((n) => n.classList.toggle("sel", n.dataset.name === name));
  }

  function drawQueueBadge() {
    for (const node of document.querySelectorAll("[data-qtask]")) {
      const n = state.queueCounts[node.dataset.qtask] || 0;
      node.textContent = String(n);
      node.hidden = n === 0;
    }
  }

  function renderCard(f, num = "") {
    const selected = actions.selected() === f.name;
    const icon = workIcon(f.name, f.repo);
    icon.append(Object.assign(el("span", { className: "badge cardq", title: "待ちの依頼" }), { hidden: true }));
    if (state.watching[f.name]) icon.append(el("span", { className: "watchmark", title: `PR を ${state.watching[f.name]} 件監視中。動いてはいないが、変化を待っている` }, [svgIcon(...EYE_ICON)]));
    const card = el("div", { className: `card${num ? " numbered" : ""}${state.working.has(f.name) ? " working" : ""}${state.alive.has(f.name) ? " alive" : ""}${selected ? " sel" : ""}` }, [
      icon,
      ...(num ? [el("span", { className: "num", textContent: num })] : []),
      el("div", { className: "title", textContent: f.title || f.name, title: f.title || f.name }),
      el("div", { className: "ctxbar" }, [el("div", { className: "fill" })]),
    ]);
    card.dataset.name = f.name;
    icon.querySelector(".cardq").dataset.qtask = f.name;
    card.draggable = true;
    card.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", f.name);
      e.dataTransfer.effectAllowed = "move";
    });
    card.addEventListener("click", () => actions.open(f.name));
    return card;
  }

  function railButton(title, content, onClick, selected) {
    const btn = el("button", { className: `rbtn${selected ? " sel" : ""}`, title, type: "button" }, content);
    btn.addEventListener("click", onClick);
    return btn;
  }

  function drawRail(items) {
    const open = railButton("サイドバーを開く", [el("span", { textContent: "☰" })], () => actions.setSideHidden(false));
    const term = railButton("ターミナルの開閉。space と t", [svgIcon(...TERM_ICON)], () => toggleTerminal());
    const works = items.filter((f) => f.column === "進行中").map((f) => {
      const btn = railButton(f.title || f.name, [workIcon(f.name, f.repo)], () => actions.open(f.name), actions.selected() === f.name);
      btn.dataset.name = f.name;
      btn.append(Object.assign(el("span", { className: "badge" }), { hidden: true }));
      btn.lastChild.dataset.qtask = f.name;
      btn.classList.toggle("working", state.working.has(f.name));
      return btn;
    });
    const usage = el("div", { className: "rbtn rusage" }, [ringsNode(), el("span", { className: "rnum" })]);
    rail.replaceChildren(open, usage, term, el("div", { className: "rsep" }), ...works);
  }

  function dropTarget(node, group) {
    const [label, stages] = group;
    node.addEventListener("dragover", (e) => {
      e.preventDefault();
      node.classList.add("dropping");
    });
    node.addEventListener("dragleave", (e) => {
      if (!node.contains(e.relatedTarget)) node.classList.remove("dropping");
    });
    node.addEventListener("drop", async (e) => {
      e.preventDefault();
      node.classList.remove("dropping");
      const f = state.features.find((x) => x.name === e.dataTransfer.getData("text/plain"));
      if (!f || stages.includes(f.column)) return;
      if (await moveCard(f.name, label)) draw();
    });
  }

  function draw() {
    if (composing) return;
    const list = host.querySelector("#list");
    if (list) sideScroll = list.scrollTop;
    const q = state.query.trim().toLowerCase();
    state.features.forEach((f) => { f.column = effectiveColumn(f); });
    const items = state.features.filter((f) => f.files.length && `${f.repo} ${f.title} ${f.name}`.toLowerCase().includes(q));
    const groups = GROUPS.map((group) => {
      const [label, stages] = group;
      const folding = label in state.shown;
      const open = !folding || state.shown[label] || Boolean(q);
      const members = items.filter((f) => stages.includes(f.column));
      const head = el("div", { className: `ghead${folding ? " folding" : ""}` }, [
        el("span", { textContent: `${folding ? (open ? "▾ " : "▸ ") : ""}${label}` }),
        el("span", { textContent: String(members.length) }),
      ]);
      if (folding) head.addEventListener("click", () => { state.shown[label] = !open; draw(); });
      dropTarget(head, group);
      const body = el("div", { className: "glist" }, open ? members.map((f, i) => renderCard(f, label === "進行中" && i < 10 ? String((i + 1) % 10) : "")) : []);
      if (open) dropTarget(body, group);
      return el("div", { className: "group" }, open ? [head, body] : [head]);
    });
    const search = el("input", { type: "search", placeholder: "作業名で絞り込む", value: state.query });
    const applySearch = () => {
      state.query = search.value;
      draw();
      const again = host.querySelector("input[type=search]");
      again.focus();
      again.setSelectionRange(again.value.length, again.value.length);
    };
    search.addEventListener("compositionstart", () => { composing = true; });
    search.addEventListener("compositionend", () => { composing = false; applySearch(); });
    search.addEventListener("input", (e) => {
      if (e.isComposing || composing) return;
      applySearch();
    });
    const reload = el("button", { textContent: "再読み込み" });
    reload.addEventListener("click", () => actions.reload());
    const fold = el("button", { textContent: "◀ 閉じる", title: "サイドバーを閉じる" });
    fold.addEventListener("click", () => actions.setSideHidden(true));
    const term = el("button", { className: "navbtn", title: "ターミナルの開閉。space と t" }, [svgIcon(...TERM_ICON), el("span", { textContent: "ターミナル" })]);
    term.addEventListener("click", () => toggleTerminal());
    const addWork = el("button", { className: "navbtn", title: "作業のフォルダを作る" }, [svgIcon(...PLUS_ICON), el("span", { textContent: "新しい作業" })]);
    addWork.addEventListener("click", () => askNewWork(async (name) => { await actions.reload(); actions.open(name); }));
    host.replaceChildren(
      el("div", { className: "top" }, [el("div", { className: "row" }, [reload, fold]), el("div", { id: "usage", className: "usage" }, [meter("5時間", state.usage && state.usage.five_hour), meter("7日", state.usage && state.usage.seven_day)]), term, addWork, search]),
      el("div", { id: "list" }, groups),
    );
    drawRail(items);
    host.querySelector("#list").scrollTop = sideScroll;
    drawQueueBadge();
    markWorking();
    markSelected();
  }

  return { draw, markWorking, markSelected, drawQueueBadge };
}
