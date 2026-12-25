import { CHAT, api, timelineUrl } from "../api.js";
import { el } from "../dom.js";
import { createComposer } from "../composer.js";
import { createGrip } from "./grip.js";
import { createRequests } from "./requests.js";
import { createStore } from "../store.js";
import { pendingNodes, renderThread, tickWorking, workingNode } from "../thread.js";
import { state } from "./model.js";

const SPLIT_KEY = "bdev-split-open";
const PANE_KEY = "bdev-pane-width";
const MIN_PANE = 280;
const MIN_CHAT = 360;
const MODELS = [["", "既定"], ["sonnet", "sonnet"], ["opus", "opus"], ["haiku", "haiku"], ["fable", "fable"]];
const EFFORTS = [["", "既定"], ["low", "low"], ["medium", "medium"], ["high", "high"], ["xhigh", "xhigh"], ["max", "max"]];

export function createWorkView(main, { openList }) {
  let splitOpen = false;
  try { splitOpen = localStorage.getItem(SPLIT_KEY) === "1"; } catch {}
  let current = null;
  let actions = null;
  let skillNames = [];
  let renders = 0;

  function stop() {
    if (current) {
      current.store.stop();
      current.requests.stop();
      clearInterval(current.ticker);
    }
    current = null;
    actions = null;
  }

  async function render(name, wantFocus, unreadFrom = "") {
    // 読み込みを待つ間に別の作業へ移ったら、古いほうは画面に触らない
    const turn = ++renders;
    stop();
    if (!name) {
      main.replaceChildren(el("p", { className: "placeholder", textContent: "左の一覧から作業を選んでください" }));
      return;
    }
    const f = state.features.find((x) => x.name === name);
    if (!f) {
      main.replaceChildren(el("p", { className: "placeholder", textContent: "見つかりませんでした" }));
      return;
    }

    const url = timelineUrl(f.name);
    document.body.classList.remove("m-art");
    const splitBtn = el("button", { className: "split", textContent: splitOpen ? "横を閉じる" : "横に開く", title: "成果物を会話の横に表示する" });
    const titleBox = el("div", { className: "mtitle", textContent: f.title || f.name, title: "クリックで題名を直す" });
    titleBox.addEventListener("click", () => {
      const input = el("input", { type: "text", className: "mtitle-edit", value: f.title || "", maxLength: 80 });
      let done = false;
      const finish = async (save) => {
        if (done) return;
        done = true;
        const next = input.value.trim();
        if (save && next && next !== f.title) {
          try {
            await api.setTitle(name, next);
            f.title = next;
          } catch (e) {
            alert(`題名を保存できませんでした: ${e.message}`);
          }
        }
        input.replaceWith(titleBox);
        titleBox.textContent = f.title || f.name;
      };
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) finish(true);
        else if (e.key === "Escape") finish(false);
      });
      input.addEventListener("blur", () => finish(true));
      titleBox.replaceWith(input);
      input.focus();
    });
    const backBtn = el("button", { className: "mback", type: "button", textContent: "‹", title: "作業の一覧へ戻る", ariaLabel: "作業の一覧へ戻る" });
    backBtn.addEventListener("click", (e) => {
      // 親へ伝えると、開いた一覧を「会話を押した」とみなしてすぐ閉じる
      e.stopPropagation();
      openList();
    });
    const segChat = el("button", { type: "button", className: "on", textContent: "会話" });
    const segArt = el("button", { type: "button", textContent: "成果物" });
    const setArt = (on) => {
      if (on && !cols.querySelector(".pane")) showPane(true);
      document.body.classList.toggle("m-art", on);
      segChat.classList.toggle("on", !on);
      segArt.classList.toggle("on", on);
    };
    segChat.addEventListener("click", () => setArt(false));
    segArt.addEventListener("click", () => setArt(true));
    const moreBtn = el("button", { className: "mmore", type: "button", textContent: "⋯", title: "そのほかの操作", ariaLabel: "そのほかの操作" });
    const headChildren = [backBtn, titleBox, el("div", { className: "mseg" }, [segChat, segArt]), moreBtn];
    headChildren.push(splitBtn);
    headChildren.push(el("a", { className: "open", textContent: "別タブで開く", href: url, target: `work-${f.name}` }));
    const log = el("div", { className: "log thread" });
    let slashKey = () => false;
    const composer = createComposer({
      work: name,
      placeholder: "",
      submit: (text) => api.addComment(name, { ...CHAT, text }),
      onChange: () => draw(),
      beforeKey: (e) => slashKey(e),
      stop: () => {
        const [created] = store.processing;
        return created ? store.cancel(created) : null;
      },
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
    if (turn !== renders) return;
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
    const mirror = (source, options) => {
      const sel = el("select", {}, options.map(([v, t]) => el("option", { value: v, textContent: t })));
      sel.value = source.value;
      sel.addEventListener("change", () => {
        source.value = sel.value;
        saveModel();
      });
      return sel;
    };
    const sheetModel = mirror(modelSel, MODELS);
    const sheetEffort = mirror(effortSel, EFFORTS);
    const ctxFill = el("i");
    const ctxText = el("span");
    const ctxIcon = el("span", { className: "ctxicon" });
    ctxIcon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></svg>';
    const ctxNode = el("span", { className: "ctxinfo", hidden: true }, [ctxIcon, ctxText, el("span", { className: "ctxbar" }, [ctxFill])]);
    const sheetCtxText = el("span");
    const sheetCtx = el("div", { className: "mrow", hidden: true }, [el("span", { textContent: "文脈の使用量" }), sheetCtxText]);
    const drawCtx = () => {
      const { tokens, window } = store.activity;
      ctxNode.hidden = !window;
      sheetCtx.hidden = !window;
      if (!window) return;
      const ratio = Math.min(1, tokens / window);
      const pct = Math.round(ratio * 100);
      ctxNode.className = `ctxinfo${ratio >= 0.9 ? " danger" : ratio >= 0.7 ? " warn" : ""}`;
      ctxFill.style.width = `${Math.max(2, pct)}%`;
      ctxText.textContent = `${pct}%`;
      sheetCtxText.textContent = `${pct}%`;
      ctxNode.title = `会話の記憶の使用量 ${Math.round(tokens / 1000).toLocaleString()}k / ${Math.round(window / 1000).toLocaleString()}k トークン`;
    };
    const opts = el("div", { className: "opts" }, [el("span", { textContent: "model" }), modelSel, el("span", { textContent: "effort" }), effortSel, optNote, ctxNode]);
    const sheet = el("div", { className: "msheet", hidden: true }, [
      el("div", { className: "mback-drop" }),
      el("div", { className: "mpanel" }, [
        el("button", { type: "button", className: "mrow mrename", textContent: "題名を直す" }),
        el("label", { className: "mrow" }, [el("span", { textContent: "model" }), sheetModel]),
        el("label", { className: "mrow" }, [el("span", { textContent: "effort" }), sheetEffort]),
        sheetCtx,
        el("a", { className: "mrow", textContent: "別タブで開く", href: url, target: `work-${f.name}` }),
      ]),
    ]);
    const setSheet = (open) => { sheet.hidden = !open; };
    moreBtn.addEventListener("click", () => setSheet(sheet.hidden));
    sheet.querySelector(".mback-drop").addEventListener("click", () => setSheet(false));
    sheet.querySelector(".mrename").addEventListener("click", () => { setSheet(false); titleBox.click(); });
    sheet.querySelector("a").addEventListener("click", () => setSheet(false));
    const permBox = el("div", { className: "permbox" });
    const composerBox = el("div", { className: "composer" }, [permBox, composer.node, opts]);
    const cols = el("div", { className: "cols" }, [el("div", { className: "chatcol" }, [log, composerBox])]);
    main.replaceChildren(el("div", { className: "mhead" }, headChildren), cols, sheet);
    const setPaneWidth = (px) => {
      cols.classList.toggle("sized", px != null);
      if (px == null) return;
      const max = Math.max(MIN_PANE, cols.getBoundingClientRect().width - MIN_CHAT);
      cols.style.setProperty("--pane-w", `${Math.min(max, Math.max(MIN_PANE, Math.round(px)))}px`);
    };
    const savePaneWidth = (px) => {
      try { localStorage.setItem(PANE_KEY, px == null ? "" : String(px)); } catch {}
    };
    const paneGrip = createGrip({
      drag: (x) => setPaneWidth(cols.getBoundingClientRect().right - x),
      done: () => savePaneWidth(Math.round(cols.querySelector(".pane").getBoundingClientRect().width)),
      reset: () => { setPaneWidth(null); savePaneWidth(null); },
    });
    const showPane = (open) => {
      cols.querySelector(".pane")?.remove();
      paneGrip.remove();
      document.body.classList.remove("resizing");
      if (open) cols.append(paneGrip, el("iframe", { className: "pane", src: url, title: "成果物" }));
      splitBtn.textContent = open ? "横を閉じる" : "横に開く";
    };
    try {
      const saved = Number(localStorage.getItem(PANE_KEY));
      if (saved) setPaneWidth(saved);
    } catch {}
    splitBtn.addEventListener("click", () => {
      splitOpen = !cols.querySelector(".pane");
      try { localStorage.setItem(SPLIT_KEY, splitOpen ? "1" : ""); } catch {}
      showPane(splitOpen);
    });
    showPane(splitOpen);
    actions = {
      focus: () => area.focus(),
      toggleSplit: () => splitBtn.click(),
      setArt,
      ensurePane: () => { if (!cols.querySelector(".pane")) showPane(true); },
      openTab: () => window.open(url, `work-${f.name}`),
    };

    const store = createStore({ work: name });
    let pinned = true;
    log.addEventListener("scroll", () => { pinned = log.scrollTop + log.clientHeight >= log.scrollHeight - 8; });
    const requests = createRequests(name, () => draw(), () => { if (pinned) log.scrollTop = log.scrollHeight; });
    const c = { store, name, requests };
    current = c;
    const drawPerms = () => {
      const list = state.permissions.get(name) || [];
      const first = list[0];
      if (!first) { permBox.replaceChildren(); return; }
      const answer = async (allow) => {
        permBox.querySelectorAll("button").forEach((b) => { b.disabled = true; });
        try {
          await api.permission(name, first.id, allow);
        } catch (e) {
          alert(`答えを送れませんでした: ${e.message}`);
        }
      };
      const diff = [];
      for (const [k, v] of first.other || []) diff.push(el("span", { textContent: `${k}: ${v}` }));
      if (first.old) diff.push(...first.old.split("\n").map((t) => el("span", { className: "del", textContent: `- ${t}` })));
      if (first.new) diff.push(...first.new.split("\n").map((t) => el("span", { className: "add", textContent: `+ ${t}` })));
      if (first.content) diff.push(...first.content.split("\n").map((t) => el("span", { className: "add", textContent: `+ ${t}` })));
      if (first.command) diff.push(el("span", { textContent: first.command }));
      const more = list.length - 1;
      const deny = el("button", { className: "pdeny", textContent: "拒否" });
      const allow = el("button", { className: "pallow", textContent: "許可", disabled: Boolean(first.truncated) });
      deny.addEventListener("click", () => answer(false));
      allow.addEventListener("click", () => answer(true));
      permBox.replaceChildren(el("div", { className: "perm" }, [
        el("div", { className: "phead" }, [el("span", { textContent: "許可が必要です" }), el("span", { className: "ptag", textContent: first.tool })]),
        el("div", { className: "ppath", textContent: first.path }),
        ...(first.truncated ? [el("div", { className: "ptrunc", textContent: "内容が長く、全部は表示できません。全部を見られないものは許可できません" })] : []),
        ...(diff.length ? [el("div", { className: "pdiff" }, diff)] : []),
        el("div", { className: "prow" }, [
          el("span", { className: "psp", textContent: more > 0 ? `答えるまで、claude はここで待っています。ほかに ${more} 件待っています` : "答えるまで、claude はここで待っています" }),
          deny,
          allow,
        ]),
      ]));
    };
    c.drawPerms = drawPerms;
    drawPerms();

    let unread = unreadFrom;
    const draw = () => {
      const mine = store.comments.filter((m) => m.file === CHAT.file && m.quote === CHAT.quote);
      const stick = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
      const keepTop = log.scrollTop;
      const focused = document.activeElement;
      log.replaceChildren(
        ...renderThread(mine, store, workingNode(store), unread, requests.nodes()),
        ...pendingNodes(composer.pending),
      );
      if (focused && focused !== document.activeElement && log.contains(focused)) focused.focus({ preventScroll: true });
      log.scrollTop = stick ? log.scrollHeight : keepTop;
      composer.setBusy(store.processing.size > 0);
      drawCtx();
    };
    store.subscribe(draw);
    c.ticker = setInterval(() => tickWorking(log), 1000);
    await store.start();
    if (turn !== renders) return;
    requests.refresh();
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
    area.addEventListener("input", () => {
      if (!unread) return;
      unread = "";
      draw();
    });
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

  const permissionsChanged = (name) => { if (current && current.name === name && current.drawPerms) current.drawPerms(); };

  return { render, stop, permissionsChanged, actions: () => actions };
}
