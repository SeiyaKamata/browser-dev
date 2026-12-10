import { createComposer } from "./composer.js";
import { hasActive, pendingNodes, renderThread } from "./thread.js";

const SKIP = "script, style, noscript, textarea, .cm-pop, .cm-trigger, .cm-orphans, .cm-crumb, .cm-approve, .cm-stale, .cm-dialog, .bdev-term-back";
const MAX_QUOTE = 400;
const norm = (s) => s.replace(/\s+/g, " ").trim();
const make = (tag, className, text) => Object.assign(document.createElement(tag), { className: className || "", textContent: text || "" });

function buildIndex(strict = false) {
  let str = "";
  const nodes = [];
  const offs = [];
  const kept = new Map();
  const selectable = (el) => {
    if (!kept.has(el)) {
      const style = getComputedStyle(el);
      const noSelect = (style.userSelect || style.webkitUserSelect) === "none";
      kept.set(el, !noSelect && (!strict || el.getClientRects().length > 0));
    }
    return kept.get(el);
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement && !n.parentElement.closest(SKIP) && selectable(n.parentElement) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const value = n.nodeValue;
    for (let i = 0; i < value.length; i++) {
      if (/\s/.test(value[i])) continue;
      str += value[i];
      nodes.push(n);
      offs.push(i);
    }
  }
  return { str, nodes, offs };
}

function locate(index, quote) {
  const key = quote.replace(/\s+/g, "");
  const ranges = [];
  if (key) {
    for (let at = index.str.indexOf(key); at >= 0; at = index.str.indexOf(key, at + key.length)) {
      const end = at + key.length - 1;
      const range = document.createRange();
      range.setStart(index.nodes[at], index.offs[at]);
      range.setEnd(index.nodes[end], index.offs[end] + 1);
      ranges.push(range);
    }
  }
  document.querySelectorAll("[data-quote]").forEach((el) => {
    if (el.dataset.quote !== quote) return;
    const range = document.createRange();
    range.selectNodeContents(el);
    ranges.push(range);
  });
  return ranges;
}

function caretAt(x, y) {
  if (document.caretPositionFromPoint) {
    const p = document.caretPositionFromPoint(x, y);
    return p && { node: p.offsetNode, offset: p.offset };
  }
  if (document.caretRangeFromPoint) {
    const r = document.caretRangeFromPoint(x, y);
    return r && { node: r.startContainer, offset: r.startOffset };
  }
  return null;
}

export function createSelection(ctx, store) {
  if (ctx.isIndex) return { mount() {}, drawAll() {}, refreshItems() {}, hasInput: () => false };

  let groups = new Map();
  let located = [];
  let orphans = [];
  let pop = null;
  let pending = null;
  let timer = 0;
  const trigger = Object.assign(make("button", "cm-trigger", "💬 コメント"), { hidden: true, type: "button" });
  const orphanButton = Object.assign(make("button", "cm-orphans"), { hidden: true, type: "button" });

  function pick(range) {
    if (!(window.CSS && CSS.highlights && window.Highlight)) return;
    if (range) CSS.highlights.set("cm-pick", new Highlight(range));
    else CSS.highlights.delete("cm-pick");
  }

  function closePopup() {
    if (!pop) return;
    pop.box.remove();
    pop = null;
    pick(null);
  }

  function placePopup(rect) {
    const { box } = pop;
    const w = box.offsetWidth;
    const h = box.offsetHeight;
    if (!rect) {
      box.style.left = `${Math.max(12, (innerWidth - w) / 2)}px`;
      box.style.top = "80px";
      return;
    }
    let top = rect.bottom + 8;
    if (top + h > innerHeight - 8) top = Math.max(8, rect.top - h - 8);
    box.style.top = `${top}px`;
    box.style.left = `${Math.min(Math.max(12, rect.left), Math.max(12, innerWidth - w - 12))}px`;
  }

  function renderPopup() {
    if (!pop) return;
    if (pop.quote === null) {
      pop.log.replaceChildren(...orphans.map((quote) => {
        const row = Object.assign(make("button", "cm-pop-row", quote.length > 80 ? `${quote.slice(0, 80)}…` : quote), { type: "button" });
        row.addEventListener("click", () => openPopup(quote, null, pop.box.parentElement));
        return row;
      }));
      return;
    }
    const list = groups.get(pop.quote) || [];
    pop.log.replaceChildren(...renderThread(list, store), ...pendingNodes(pop.composer.pending));
    pop.log.scrollTop = pop.log.scrollHeight;
  }

  function openPopup(quote, rect, container = document.body) {
    closePopup();
    const box = make("div", "cm-box cm-pop");
    const head = make("div", "cm-pop-head");
    const label = quote === null ? "場所の見つからないコメント" : `「${quote.length > 60 ? `${quote.slice(0, 60)}…` : quote}」`;
    const close = Object.assign(make("button", "cm-pop-close", "×"), { type: "button", title: "閉じる" });
    close.addEventListener("click", closePopup);
    head.append(make("span", "cm-pop-quote", label), close);
    const log = make("div", "cm-pop-log thread");
    box.append(head, log);
    pop = { box, quote, log, area: null, composer: { pending: [] } };
    if (quote !== null) {
      const composer = createComposer({
        work: ctx.work,
        placeholder: "コメントを書く。Enter で送信、Shift と Enter で改行",
        submit: (text) => store.add({ file: ctx.fileKey, quote, text }),
        onChange: renderPopup,
      });
      box.append(composer.node);
      pop.composer = composer;
      pop.area = composer.area;
    }
    container.append(box);
    renderPopup();
    placePopup(rect);
    if (pop.area) pop.area.focus();
  }

  function drawOrphans() {
    orphanButton.hidden = !orphans.length;
    orphanButton.textContent = `場所の見つからないコメント ${orphans.length}`;
  }

  function drawAll() {
    const index = buildIndex();
    let strict = null;
    groups = new Map();
    for (const c of store.comments) {
      if (c.file !== ctx.fileKey) continue;
      if (!groups.has(c.quote)) groups.set(c.quote, []);
      groups.get(c.quote).push(c);
    }
    located = [];
    orphans = [];
    const has = [];
    const wait = [];
    for (const [quote, list] of groups) {
      let ranges = locate(index, quote);
      if (!ranges.length) {
        strict = strict || buildIndex(true);
        ranges = locate(strict, quote);
      }
      if (!ranges.length) {
        orphans.push(quote);
        continue;
      }
      ranges.forEach((range) => located.push({ quote, range }));
      (hasActive(list, store) ? wait : has).push(...ranges);
    }
    if (window.CSS && CSS.highlights && window.Highlight) {
      CSS.highlights.set("cm-has", new Highlight(...has));
      CSS.highlights.set("cm-wait", new Highlight(...wait));
    }
    drawOrphans();
    renderPopup();
  }

  function checkSelection() {
    trigger.hidden = true;
    const sel = getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    const active = document.activeElement;
    if (active && /^(TEXTAREA|INPUT)$/.test(active.tagName)) return;
    const range = sel.getRangeAt(0);
    const node = range.commonAncestorContainer;
    const parent = node.nodeType === 1 ? node : node.parentElement;
    if (!parent || parent.closest(SKIP)) return;
    const keyed = parent.closest("[data-quote]");
    const quote = keyed ? keyed.dataset.quote : norm(sel.toString()).slice(0, MAX_QUOTE);
    if (!quote) return;
    const container = parent.closest("dialog[open]") || document.body;
    if (trigger.parentElement !== container) container.append(trigger);
    const rects = range.getClientRects();
    const rect = rects.length ? rects[rects.length - 1] : range.getBoundingClientRect();
    pending = { quote, rect, container, range: range.cloneRange() };
    trigger.style.left = `${Math.min(Math.max(8, rect.right), innerWidth - 120)}px`;
    trigger.style.top = `${Math.min(rect.bottom + 6, innerHeight - 40)}px`;
    trigger.hidden = false;
  }

  function mount() {
    document.body.append(trigger, orphanButton);
    trigger.addEventListener("mousedown", (e) => e.preventDefault());
    trigger.addEventListener("click", () => {
      const target = pending;
      trigger.hidden = true;
      getSelection().removeAllRanges();
      if (target) {
        openPopup(target.quote, target.rect, target.container);
        pick(target.range);
      }
    });
    orphanButton.addEventListener("click", () => openPopup(null, null));
    document.addEventListener("selectionchange", () => {
      trigger.hidden = true;
      clearTimeout(timer);
      timer = setTimeout(checkSelection, 250);
    });
    document.addEventListener("mousedown", (e) => {
      if (!pop || pop.box.contains(e.target) || orphanButton.contains(e.target)) return;
      if (!pop.area || !pop.area.value.trim()) closePopup();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || !pop) return;
      e.preventDefault();
      e.stopPropagation();
      closePopup();
    }, true);
    document.addEventListener("click", (e) => {
      if (e.target.closest(SKIP) || e.target.closest("a, button, input, textarea, select, summary")) return;
      const sel = getSelection();
      if (sel && !sel.isCollapsed) return;
      const at = caretAt(e.clientX, e.clientY);
      if (!at) return;
      const hits = located.filter(({ range }) => {
        try {
          return range.isPointInRange(at.node, at.offset);
        } catch {
          return false;
        }
      });
      if (!hits.length) return;
      hits.sort((a, b) => a.range.toString().length - b.range.toString().length);
      openPopup(hits[0].quote, { left: e.clientX, top: e.clientY, bottom: e.clientY }, e.target.closest("dialog[open]") || document.body);
    });
    drawAll();
  }

  return {
    mount,
    drawAll,
    refreshItems: drawAll,
    hasInput: () => Boolean(pop && pop.area && (pop.area.value.trim() || document.activeElement === pop.area)),
  };
}
