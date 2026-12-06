import { CHAT, ROOT, api, artifactUrl } from "../api.js";
import { el } from "../dom.js";
import { createComposer } from "../composer.js";
import { createStore } from "../store.js";
import { pendingNodes, renderThread } from "../thread.js";
import { state } from "./model.js";

const SPLIT_KEY = "bdev-split-open";
const MODELS = [["", "既定"], ["sonnet", "sonnet"], ["opus", "opus"], ["haiku", "haiku"], ["fable", "fable"]];
const EFFORTS = [["", "既定"], ["low", "low"], ["medium", "medium"], ["high", "high"], ["xhigh", "xhigh"], ["max", "max"]];

export function createWorkView(main) {
  let splitOpen = false;
  try { splitOpen = localStorage.getItem(SPLIT_KEY) === "1"; } catch {}
  let current = null;
  let actions = null;
  let skillNames = [];

  function stop() {
    if (current) current.store.stop();
    current = null;
    actions = null;
  }

  async function render(name, wantFocus) {
    stop();
    if (!name) {
      main.replaceChildren(el("p", { className: "placeholder", textContent: "左の一覧から作業を選んでください" }));
      return;
    }
    const isRoot = name === ROOT;
    const f = isRoot ? null : state.features.find((x) => x.name === name);
    if (!isRoot && !f) {
      main.replaceChildren(el("p", { className: "placeholder", textContent: "見つかりませんでした" }));
      return;
    }

    const url = isRoot ? "" : artifactUrl(f.name);
    const splitBtn = el("button", { textContent: splitOpen ? "横を閉じる" : "横に開く", title: "成果物を会話の横に表示する" });
    const headChildren = [el("div", { className: "mtitle", textContent: isRoot ? "受付" : f.title || f.name })];
    if (!isRoot) {
      headChildren.push(splitBtn);
      headChildren.push(el("a", { className: "open", textContent: "別タブで開く", href: url, target: `work-${f.name}` }));
    }
    const log = el("div", { className: "log thread" });
    let slashKey = () => false;
    const composer = createComposer({
      work: name,
      placeholder: isRoot ? "新しい依頼を書く。Enter で送信、Shift と Enter で改行" : "メッセージを書く。Enter で送信、Shift と Enter で改行",
      submit: (text) => api.addComment(name, { ...CHAT, text }),
      onChange: () => draw(),
      beforeKey: (e) => slashKey(e),
    });
    const { area, fit } = composer;
    const modelSel = el("select", {}, MODELS.map(([v, t]) => el("option", { value: v, textContent: t })));
    const effortSel = el("select", {}, EFFORTS.map(([v, t]) => el("option", { value: v, textContent: t })));
    const optNote = el("span", { className: "note" });
    try {
      const saved = await api.model(name);
      modelSel.value = saved.model || "";
      effortSel.value = saved.effort || "";
    } catch {}
    const saveModel = async () => {
      try {
        await api.setModel(name, { model: modelSel.value, effort: effortSel.value });
        optNote.textContent = "選びました。動いていない間に、起動し直されます";
        setTimeout(() => { optNote.textContent = ""; }, 4000);
      } catch (e) {
        alert(`モデルの設定を保存できませんでした: ${e.message}`);
      }
    };
    modelSel.addEventListener("change", saveModel);
    effortSel.addEventListener("change", saveModel);
    const opts = el("div", { className: "opts" }, [el("span", { textContent: "model" }), modelSel, el("span", { textContent: "effort" }), effortSel, optNote]);
    const composerBox = el("div", { className: "composer" }, [composer.node, opts]);
    const cols = el("div", { className: "cols" }, [el("div", { className: "chatcol" }, [log, composerBox])]);
    main.replaceChildren(el("div", { className: "mhead" }, headChildren), cols);
    const showPane = (open) => {
      cols.querySelector(".pane")?.remove();
      if (open && !isRoot) cols.append(el("iframe", { className: "pane", src: url, title: "成果物" }));
      splitBtn.textContent = open ? "横を閉じる" : "横に開く";
    };
    splitBtn.addEventListener("click", () => {
      splitOpen = !cols.querySelector(".pane");
      try { localStorage.setItem(SPLIT_KEY, splitOpen ? "1" : ""); } catch {}
      showPane(splitOpen);
    });
    if (!isRoot) showPane(splitOpen);
    actions = {
      focus: () => area.focus(),
      toggleSplit: isRoot ? null : () => splitBtn.click(),
      openTab: isRoot ? null : () => window.open(url, `work-${f.name}`),
    };

    const store = createStore({ work: name });
    const c = { store };
    current = c;

    const draw = () => {
      const mine = store.comments.filter((m) => m.file === CHAT.file && m.quote === CHAT.quote);
      const stick = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
      log.replaceChildren(
        ...renderThread(mine, store),
        ...pendingNodes(composer.pending),
      );
      if (stick) log.scrollTop = log.scrollHeight;
    };
    store.subscribe(draw);
    await store.start();
    draw();
    log.scrollTop = log.scrollHeight;

    const slashMenu = el("div", { className: "slashmenu", hidden: true });
    composerBox.append(slashMenu);
    let slashItems = [];
    let slashIndex = 0;
    const hideSlash = () => { slashMenu.hidden = true; slashItems = []; };
    const pickSlash = (skill) => {
      area.value = `/${skill} `;
      fit();
      hideSlash();
      area.focus();
      area.setSelectionRange(area.value.length, area.value.length);
    };
    const drawSlash = () => {
      slashMenu.replaceChildren(...slashItems.map((skill, i) => {
        const row = el("div", { className: `sl${i === slashIndex ? " on" : ""}`, textContent: `/${skill}` });
        row.addEventListener("mousedown", (e) => { e.preventDefault(); pickSlash(skill); });
        return row;
      }));
      slashMenu.hidden = slashItems.length === 0;
      slashMenu.querySelector(".on")?.scrollIntoView({ block: "nearest" });
    };
    const updateSlash = async () => {
      const m = /^\/([^\s]*)$/.exec(area.value);
      if (!m) { hideSlash(); return; }
      if (!skillNames.length) skillNames = await api.skills().catch(() => []);
      const q = m[1].toLowerCase();
      const starts = skillNames.filter((n) => n.toLowerCase().startsWith(q));
      const rest = skillNames.filter((n) => !n.toLowerCase().startsWith(q) && n.toLowerCase().includes(q));
      slashItems = [...starts, ...rest].slice(0, 30);
      slashIndex = 0;
      drawSlash();
    };
    area.addEventListener("input", updateSlash);
    area.addEventListener("blur", hideSlash);
    slashKey = (e) => {
      if (slashMenu.hidden || e.isComposing || e.keyCode === 229) return false;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        slashIndex = (slashIndex + (e.key === "ArrowDown" ? 1 : slashItems.length - 1)) % slashItems.length;
        drawSlash();
        return true;
      }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
        e.preventDefault();
        pickSlash(slashItems[slashIndex]);
        return true;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        hideSlash();
        return true;
      }
      return false;
    };
    if (wantFocus) composer.focus();
  }

  return { render, stop, actions: () => actions };
}
