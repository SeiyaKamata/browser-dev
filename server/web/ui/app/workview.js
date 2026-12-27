import { CHAT, api, timelineUrl } from "../api.js";
import { el } from "../dom.js";
import { createComposer } from "../composer.js";
import { createArtifactPane } from "./artifact-pane.js";
import { createAutopilot } from "./autopilot.js";
import { createContextMeter } from "./context-meter.js";
import { createJumpButton } from "./jump.js";
import { createMobileSheet } from "./mobile-sheet.js";
import { createModelPicker } from "./model-picker.js";
import { drawPermission } from "./permission-card.js";
import { createRequests } from "./requests.js";
import { askRewind } from "../rewind.js";
import { stopSpeaking } from "../speak.js";
import { createStore } from "../store.js";
import { firstShown, pendingNodes, renderThread, tickWorking, workingNode } from "../thread.js";
import { state } from "./model.js";
import { attachSlashMenu } from "./slash-menu.js";
import { createTitle } from "./title-edit.js";

const PAGE = 30;
// スマホで成果物を開いたまま再読み込みしたときに、同じ画面に戻すための控え
const ART_KEY = "bdev-art-open";

export function createWorkView(main, { openList }) {
  let current = null;
  let actions = null;
  let renders = 0;
  let restored = false;

  function stop() {
    stopSpeaking();
    if (current) {
      current.store.stop();
      current.requests.stop();
      current.autopilot.stop();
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
    const cols = el("div", { className: "cols" });
    const pane = createArtifactPane(cols, url);
    const titleBox = createTitle(name, f);
    const backBtn = el("button", { className: "mback", type: "button", textContent: "‹", title: "作業の一覧へ戻る", ariaLabel: "作業の一覧へ戻る" });
    backBtn.addEventListener("click", (e) => {
      // 親へ伝えると、開いた一覧を「会話を押した」とみなしてすぐ閉じる
      e.stopPropagation();
      openList();
    });
    const segChat = el("button", { type: "button", className: "on", textContent: "会話" });
    const segArt = el("button", { type: "button", textContent: "成果物" });
    const setArt = (on) => {
      if (on) pane.ensure();
      document.body.classList.toggle("m-art", on);
      segChat.classList.toggle("on", !on);
      segArt.classList.toggle("on", on);
      try { sessionStorage.setItem(ART_KEY, on ? name : ""); } catch {}
    };
    segChat.addEventListener("click", () => setArt(false));
    segArt.addEventListener("click", () => setArt(true));
    const moreBtn = el("button", { className: "mmore", type: "button", textContent: "⋯", title: "そのほかの操作", ariaLabel: "そのほかの操作" });
    const headChildren = [backBtn, titleBox, el("div", { className: "mseg" }, [segChat, segArt]), moreBtn];
    headChildren.push(pane.button, pane.foldButton);
    const openLink = el("a", { className: "open", textContent: "別タブで開く", href: url, target: `work-${f.name}` });
    openLink.addEventListener("click", () => { openLink.href = pane.pageUrl(); });
    headChildren.push(openLink);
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
    const picker = await createModelPicker(name);
    if (turn !== renders) return;
    const meter = createContextMeter();
    const opts = el("div", { className: "opts" }, [...picker.nodes, meter.node]);
    const sheet = createMobileSheet({ button: moreBtn, pageUrl: pane.pageUrl, target: `work-${f.name}`, rows: [...picker.rows, meter.row], onRename: () => titleBox.click() });
    const autopilot = createAutopilot(name);
    headChildren.push(autopilot.button);
    sheet.querySelector(".mpanel").append(autopilot.row);
    const permBox = el("div", { className: "permbox" });
    const composerBox = el("div", { className: "composer" }, [permBox, autopilot.bar, composer.node, opts]);
    const jump = createJumpButton(log);
    composerBox.append(jump.node);
    cols.prepend(el("div", { className: "chatcol" }, [log, composerBox]));
    main.replaceChildren(el("div", { className: "mhead" }, headChildren), cols, sheet);
    pane.mount();
    if (!restored) {
      restored = true;
      let saved = "";
      try { saved = sessionStorage.getItem(ART_KEY) || ""; } catch {}
      if (saved === name) setArt(true);
    }
    actions = {
      focus: () => { pane.showChat(); area.focus(); },
      toggleChat: pane.toggleChat,
      toggleSplit: () => pane.button.click(),
      setArt,
      ensurePane: pane.ensure,
      openTab: () => window.open(pane.pageUrl(), `work-${f.name}`),
    };

    const store = createStore({ work: name });
    let pinned = true;
    // 末尾からの件数で数えると、返事が届くたびに読んでいる先頭が消えるので、隠す件数を固定する
    let hidden = null;
    log.addEventListener("scroll", () => {
      pinned = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
      if (!hidden || log.scrollTop > 200) return;
      const fromBottom = log.scrollHeight - log.scrollTop;
      hidden = Math.max(0, hidden - PAGE);
      draw();
      log.scrollTop = log.scrollHeight - fromBottom;
    });
    const requests = createRequests(name, () => draw(), () => { if (pinned) log.scrollTop = log.scrollHeight; });
    const c = { store, name, requests, autopilot };
    current = c;
    c.drawPerms = () => {
      const asked = state.permissions.get(name) || [];
      if (asked.length) pane.showChat();
      drawPermission(permBox, name, asked);
    };
    c.drawPerms();

    let unread = unreadFrom;
    const draw = () => {
      const mine = store.comments.filter((m) => m.file === CHAT.file && m.quote === CHAT.quote && !m.rewound);
      const stick = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
      const keepTop = log.scrollTop;
      const focused = document.activeElement;
      if (hidden === null && mine.length) hidden = firstShown(mine, unread, PAGE);
      log.replaceChildren(
        ...renderThread(mine, store, workingNode(store), unread, requests.nodes(), hidden || 0),
        ...pendingNodes(composer.pending),
      );
      if (focused && focused !== document.activeElement && log.contains(focused)) focused.focus({ preventScroll: true });
      log.scrollTop = stick ? log.scrollHeight : keepTop;
      composer.setBusy(store.processing.size > 0);
      jump.update();
      meter.draw(store.activity);
    };
    store.onRewind = async (m) => {
      const choice = await askRewind();
      if (!choice) return;
      let result;
      try {
        result = await store.rewind(m.created, choice === "files");
      } catch (e) {
        alert(`戻せませんでした: ${e.message}`);
        return;
      }
      if (turn !== renders) return;
      area.value = [result.text, area.value].filter(Boolean).join("\n");
      fit();
      hidden = null;
      await store.refresh();
      log.scrollTop = log.scrollHeight;
      composer.focus();
    };
    store.subscribe(draw);
    c.ticker = setInterval(() => tickWorking(log), 1000);
    await store.start();
    if (turn !== renders) return;
    requests.refresh();
    log.scrollTop = log.scrollHeight;

    area.addEventListener("input", () => {
      if (!unread) return;
      unread = "";
      draw();
    });
    slashKey = attachSlashMenu({ box: composerBox, area, fit });
    if (wantFocus) composer.focus();
  }

  const permissionsChanged = (name) => { if (current && current.name === name && current.drawPerms) current.drawPerms(); };

  return { render, stop, permissionsChanged, actions: () => actions };
}
