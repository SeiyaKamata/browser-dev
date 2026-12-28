import { el as tag } from "../dom.js";
import { ask } from "./ask.js";
import { createFileList } from "./files.js";
import { createReviewers } from "./reviewers.js";
import { NEXT, prStages } from "./stages.js";

(async () => {
  const parts = decodeURIComponent(location.pathname).split("/").filter(Boolean);
  const at = parts.indexOf("_work");
  const name = at >= 0 ? parts[at + 1] : parts[parts.length - 2];
  const enc = encodeURIComponent;
  const title = document.getElementById("title");
  const summary = document.getElementById("summary");
  const files = document.getElementById("files");
  title.textContent = "\u00a0";
  document.title = name;

  let archived = [];
  const renderFiles = createFileList({
    node: files,
    name,
    reload: async () => { notice = ""; await loadWork(); },
    warn: (text) => prNote(text),
  });
  const reviewers = createReviewers({ name, draw: () => draw(), warn: (text) => prNote(text) });
  const tl = document.getElementById("tl");
  const STATUS = [["todo", "未着手"], ["doing", "作業中"], ["done", "完了"], ["blocked", "止まり"]];
  const KIND_ADD = [["step", "手順"], ["pr", "PR"]];
  let list = [];
  let doc = { rev: -1, items: [] };
  let notice = "";
  const url = `/api/works/${enc(name)}/timeline`;

  async function send(ops) {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ops }) });
    if (res.status === 409) notice = "他で更新されていたので、読み込み直しました。もう一度操作してください";
    else if (!res.ok) notice = `保存できませんでした: ${(await res.json().catch(() => ({}))).error || res.status}`;
    else notice = "";
    await refresh(true);
  }
  async function refresh(force) {
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (!res.ok) return;
      const next = await res.json();
      if (!force && next.rev === doc.rev) return;
      if (!force && tl.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
      doc = next;
      docReady = true;
      draw();
    } catch {}
  }

  const open = new Set();
  const groupOpen = new Map();
  let prOnly = false;
  try { prOnly = localStorage.getItem("bdev-tl-pronly") === "1"; } catch {}
  function inline(node, value, save, multiline) {
    const input = tag(multiline ? "textarea" : "input", { value, className: "inl" });
    const fit = () => { if (multiline) { input.style.height = "auto"; input.style.height = `${input.scrollHeight}px`; } };
    node.replaceWith(input);
    input.focus();
    fit();
    let done = false;
    const finish = (commit) => {
      if (done) return;
      done = true;
      if (commit && input.value !== value) save(input.value); else draw();
    };
    input.addEventListener("input", fit);
    input.addEventListener("blur", () => finish(true));
    input.addEventListener("keydown", (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Escape") finish(false);
      if (e.key === "Enter" && !(multiline && !e.metaKey && !e.ctrlKey)) { e.preventDefault(); finish(true); }
    });
  }

  let dragging = null;
  const endDrag = () => { dragging = null; document.body.classList.remove("dragging"); document.querySelectorAll(".gap.over").forEach((n) => n.classList.remove("over")); };

  function fileChip(f) {
    const known = list.find((x) => x.name === f);
    return tag("a", { className: `chip${known ? "" : " missing"}`, href: `./${enc(f)}`, textContent: known ? (known.title || f) : f, title: known ? f : "まだありません" });
  }

  function chipWithRemove(node, onRemove) {
    const x = tag("button", { className: "chipx", textContent: "×", title: "外す" });
    x.addEventListener("click", onRemove);
    return tag("span", { className: "chipbox" }, [node, x]);
  }

  function picker(label, options, onPick) {
    if (!options.length) return null;
    const add = tag("button", { className: "k-btn ghost sm", textContent: label });
    const wrap = tag("span", { className: "popwrap" }, [add]);
    add.addEventListener("click", () => {
      const search = tag("input", { className: "k-menu-search", placeholder: "探す" });
      const listNode = tag("div", { className: "k-menu-list" });
      const pop = tag("div", { className: "pop k-menu" }, [search, listNode]);
      const fill = () => {
        const q = search.value.trim().toLowerCase();
        const hits = options.filter(([, t]) => t.toLowerCase().includes(q));
        listNode.replaceChildren(...(hits.length ? hits.map(([v, t]) => {
          const row = tag("button", { type: "button", className: "k-menu-item", textContent: t });
          row.addEventListener("mousedown", (e) => e.preventDefault());
          row.addEventListener("click", () => onPick(v));
          return row;
        }) : [tag("div", { className: "k-menu-empty", textContent: "見つかりません" })]));
      };
      fill();
      wrap.append(pop);
      search.focus();
      search.addEventListener("input", fill);
      search.addEventListener("keydown", (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "Escape") draw();
        if (e.key === "Enter") { const first = listNode.querySelector(".k-menu-item"); if (first) first.click(); }
      });
      search.addEventListener("blur", () => draw());
    });
    return wrap;
  }

  function renderDetail(item, edit) {
    const row = (label, content) => tag("div", { className: "drow" }, [tag("div", { className: "dlabel", textContent: label }), tag("div", { className: "dbody" }, content)]);
    const text = (key, label, addLabel, multi) => {
      const value = item[key] || "";
      if (!value) {
        const add = tag("button", { className: "k-btn ghost sm", textContent: addLabel });
        add.addEventListener("click", () => inline(add, "", (v) => edit({ [key]: v }), multi));
        return row(label, [add]);
      }
      const view = tag("div", { className: `dtext${multi ? " multi" : ""}`, textContent: value, title: "クリックで直す" });
      view.addEventListener("click", () => inline(view, value, (v) => edit({ [key]: v }), multi));
      return row(label, [view]);
    };
    const files = (item.files || []).map((f) => chipWithRemove(fileChip(f), () => edit({ files: item.files.filter((x) => x !== f) })));
    const filesAdd = picker("＋ 成果物を紐づける", list.filter((f) => !(item.files || []).includes(f.name)).map((f) => [f.name, f.title && f.title !== f.name ? `${f.title}　${f.name}` : f.name]), (name) => edit({ files: [...(item.files || []), name] }));
    return tag("div", { className: "detail" }, [
      row("担当", [tag("div", { className: "k-seg" }, [["ai", "AI"], ["human", "人"]].map(([v, t]) => {
        const b = tag("button", { textContent: t, className: (item.owner || "ai") === v ? "on" : "" });
        b.addEventListener("click", () => { if ((item.owner || "ai") !== v) edit({ owner: v }); });
        return b;
      }))]),
      text("instruction", "人の指示", "＋ AI への指示を書く", true),
      text("body", "本文", "＋ 本文を書く", true),
      text("result", "結果", "＋ 結果を書く", false),
      row("成果物", [...files, ...(filesAdd ? [filesAdd] : [])]),
    ]);
  }

  function attachDrag(handle, box, item) {
    handle.addEventListener("dragstart", (e) => {
      dragging = item.id;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", item.id);
      e.dataTransfer.setDragImage(box, 12, 12);
      setTimeout(() => { box.classList.add("ghosted"); document.body.classList.add("dragging"); }, 0);
    });
    handle.addEventListener("dragend", () => { box.classList.remove("ghosted"); endDrag(); });
  }

  function renderItem(item) {
    if (item.kind === "pr") return renderPrItem(item);
    const edit = (fields) => send([{ op: "set", id: item.id, item_rev: item.rev, fields }]);
    const status = tag("select", { className: "stat", title: "状態" }, STATUS.map(([v, t]) => tag("option", { value: v, textContent: t })));
    status.value = item.status;
    status.addEventListener("change", () => edit({ status: status.value }));
    const handle = tag("span", { className: "grip", textContent: "⠿", title: "ドラッグで並べ替え", draggable: true });
    const title = tag("span", { className: "tt", textContent: item.title, title: open.has(item.id) ? "クリックで直す" : "" });
    title.addEventListener("click", (e) => { if (open.has(item.id)) { e.stopPropagation(); inline(title, item.title, (v) => edit({ title: v })); } });
    const ownerOf = (i) => i.owner || "ai";
    const owner = tag("button", { className: `k-chip ${ownerOf(item)}`, textContent: ownerOf(item) === "human" ? "人" : "AI", title: ownerOf(item) === "human" ? "人が行う。クリックで AI に切り替え" : "AI が行う。クリックで人に切り替え" });
    owner.addEventListener("click", () => edit({ owner: ownerOf(item) === "human" ? "ai" : "human" }));
    const trow = tag("div", { className: "trow" }, [owner, ...(item.kind === "note" ? [tag("span", { className: "k-chip", textContent: "メモ" })] : []), title]);
    const del = tag("button", { className: "k-btn ghost icon sm", title: "消す" });
    del.innerHTML = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.6 9h6.8L12 4M6.5 6.5v4.5M9.5 6.5v4.5"/></svg>';
    del.addEventListener("click", async () => { if (await ask("消しますか", `「${item.title}」を消します。`, "消す")) send([{ op: "remove", id: item.id }]); });
    const main = tag("div", { className: "main" }, [trow]);
    const isOpen = open.has(item.id);
    if (!isOpen) {
      const meta = [item.instruction ? `指示: ${item.instruction}` : "", item.result ? `結果: ${item.result}` : "", item.pr].filter(Boolean);
      if (meta.length) main.append(tag("div", { className: "tmeta", textContent: meta.join(" ・ ") }));
      if ((item.files || []).length) main.append(tag("div", { className: "chips" }, item.files.map(fileChip)));
    } else {
      main.append(renderDetail(item, edit));
    }
    const side = tag("div", { className: "side" });
    if (item.kind === "step" && ownerOf(item) === "ai" && (item.status === "todo" || item.status === "blocked")) {
      const go = tag("button", { className: "k-btn sm primary", textContent: "AI に頼む", title: "この作業の会話に、この手順の依頼を送ります" });
      go.addEventListener("click", async () => {
        go.disabled = true;
        const detail = [item.instruction ? `指示: ${item.instruction}` : "", item.result ? `前回の結果: ${item.result}` : ""].filter(Boolean).join("\n");
        const ok = await sayToChat(`手順書の手順「${item.title}」(${item.id}) を進めてください。始めたら bdev-timeline で状態を作業中にし、終わったら完了にして結果を書いてください。${detail ? "\n" + detail : ""}`);
        go.textContent = ok ? "会話に送りました" : "送れませんでした";
      });
      side.append(go);
    }
    side.append(tag("span", { className: "acts" }, [del]));
    const tone = item.status === "blocked" ? "attn" : item.status === "done" ? "done" : ownerOf(item) === "human" ? "human" : item.status === "doing" ? "run" : "";
    const box = tag("div", { className: `it s-${item.status} k-${item.kind} t-${tone}` }, [handle, status, main, side]);
    box.addEventListener("click", (e) => {
      if (e.target.closest("button, a, input, textarea, select, .grip, .detail, .dbody, .inl")) return;
      open.has(item.id) ? open.delete(item.id) : open.add(item.id);
      draw();
    });
    attachDrag(handle, box, item);
    return box;
  }

  function gap(before) {
    const plus = tag("button", { className: "plus", textContent: "＋", title: "ここに足す" });
    const node = tag("div", { className: "gap" }, [plus]);
    plus.addEventListener("click", () => {
      let owner = "ai";
      let kind = "step";
      const input = tag("input", { className: "newitem", placeholder: "やることを書いて Enter。Esc でやめる" });
      const seg = (items, get, set) => {
        const box = tag("span", { className: "k-seg sm" });
        const paint = () => [...box.children].forEach((b, i) => b.classList.toggle("on", items[i][0] === get()));
        items.forEach(([v, t]) => {
          const b = tag("button", { type: "button", textContent: t });
          b.addEventListener("mousedown", (e) => e.preventDefault());
          b.addEventListener("click", () => { set(v); paint(); input.focus(); });
          box.append(b);
        });
        paint();
        return box;
      };
      const cands = tag("div", { className: "k-menu-list" });
      const candBox = tag("div", { className: "pop k-menu", hidden: true, style: "width:460px; top:100%; left:0" }, [cands]);
      let candidates = null;
      const fillCands = () => {
        const q = input.value.trim().toLowerCase();
        const hits = (candidates || []).filter((c) => `${c.title} ${c.repo} ${c.number}`.toLowerCase().includes(q));
        candBox.hidden = kind !== "pr" || !hits.length || /^https?:/.test(q);
        cands.replaceChildren(...hits.map((c) => {
          const row = tag("button", { type: "button", className: "k-menu-item", textContent: `${c.title}　${c.repo.split("/").pop()} #${c.number}` });
          row.addEventListener("mousedown", (e) => e.preventDefault());
          row.addEventListener("click", () => { input.value = c.url; finish(true); });
          return row;
        }));
      };
      const onKind = async (v) => {
        kind = v;
        input.placeholder = kind === "pr" ? "PR の URL を貼る。まだ無ければ、PR の名前を書いて Enter。下から選んでもよい" : "やることを書いて Enter。Esc でやめる";
        if (kind === "pr" && candidates === null) {
          candidates = [];
          try { candidates = (await (await fetch(`/api/works/${enc(name)}/prs/candidates`)).json()).prs || []; } catch {}
        }
        fillCands();
      };
      input.addEventListener("input", fillCands);
      const form = tag("div", { className: "addform" }, [seg([["ai", "AI"], ["human", "人"]], () => owner, (v) => { owner = v; }), seg(KIND_ADD, () => kind, onKind), input]);
      form.querySelectorAll(".k-seg")[1].addEventListener("click", () => { form.querySelectorAll(".k-seg")[0].querySelectorAll("button").forEach((b, i) => b.classList.toggle("on", ["ai", "human"][i] === owner)); });
      form.append(candBox);
      node.classList.add("editing");
      node.replaceChildren(form);
      input.focus();
      let done = false;
      const finish = (commit) => {
        if (done) return;
        const text = input.value.trim();
        if (!commit || !text) { done = true; draw(); return; }
        done = true;
        if (kind === "pr") {
          const m = PR_RE.exec(text);
          if (!m) { send([{ op: "add", title: text, pr: "", kind: "pr", owner: "ai", before: before || null }]); return; }
          const prUrl = `https://${m[0]}`;
          prPost("add", { url: prUrl }).then((ok) => { if (!ok) done = false; else send([{ op: "add", title: `${m[1].split("/").pop()} #${m[2]}`, pr: prUrl, kind: "pr", owner: "ai", before: before || null }]).then(loadPrs); });
          return;
        }
        send([{ op: "add", title: text, before: before || null, kind, owner }]);
      };
      let pressing = false;
      form.addEventListener("mousedown", () => { pressing = true; setTimeout(() => { pressing = false; input.focus(); }, 0); });
      form.addEventListener("focusout", (e) => { if (!pressing && !form.contains(e.relatedTarget)) finish(Boolean(input.value.trim())); });
      input.addEventListener("keydown", (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "Enter") { e.preventDefault(); finish(true); }
        if (e.key === "Escape") finish(false);
      });
    });
    node.addEventListener("dragover", (e) => { if (dragging) { e.preventDefault(); node.classList.add("over"); } });
    node.addEventListener("dragleave", () => node.classList.remove("over"));
    node.addEventListener("drop", (e) => {
      e.preventDefault();
      const id = dragging;
      endDrag();
      if (id) send([{ op: "place", id, before: before || null }]);
    });
    return node;
  }

  function renderLine() {
    const line = tag("div", { className: "line" });
    if (prOnly) {
      line.classList.add("flat");
      for (const item of doc.items.filter((x) => x.kind === "pr")) line.append(renderItem(item));
      return line;
    }
    const items = doc.items;
    for (let i = 0; i < items.length;) {
      const group = items[i].group || "";
      let j = i + 1;
      while (group && j < items.length && items[j].group === group) j++;
      if (!group || j - i < 2) {
        line.append(gap(items[i].id), renderItem(items[i]));
        i++;
        continue;
      }
      const run = items.slice(i, j);
      const status = run.some((x) => x.status === "blocked") ? "blocked" : run.some((x) => x.status === "doing") ? "doing" : run.every((x) => x.status === "done") ? "done" : "todo";
      const isOpen = groupOpen.has(group) ? groupOpen.get(group) : status === "doing" || status === "blocked";
      line.append(gap(run[0].id), renderGroup(group, run, status, isOpen));
      if (isOpen) for (const item of run) line.append(...(item === run[0] ? [] : [gap(item.id)]), renderItem(item));
      i = j;
    }
    line.append(gap(null));
    return line;
  }

  function renderGroup(group, run, status, isOpen) {
    const done = run.filter((x) => x.status === "done").length;
    const now = run.find((x) => x.status === "doing") || run.find((x) => x.status === "blocked") || run.find((x) => x.status !== "done");
    const chev = tag("span", { className: "gchev", textContent: isOpen ? "▾" : "▸" });
    const count = tag("span", { className: `k-chip ${status === "done" ? "ok" : status === "doing" ? "accent" : status === "blocked" ? "danger" : ""}`, textContent: `${done} / ${run.length}` });
    const main = tag("div", { className: "main" }, [tag("div", { className: "trow" }, [tag("span", { className: "tt gname", textContent: group })])]);
    if (!isOpen && now) main.append(tag("div", { className: "tmeta", textContent: `${now.status === "blocked" ? "止まり" : "いま"}: ${now.title}` }));
    const box = tag("div", { className: `it grp s-${status} t-${status === "blocked" ? "attn" : status === "doing" ? "run" : status === "done" ? "done" : ""}${isOpen ? " open" : ""}` }, [chev, count, main, tag("span", { className: "side" })]);
    box.addEventListener("click", () => { groupOpen.set(group, !isOpen); draw(); });
    return box;
  }

  const PR_RE = /github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)/;
  const prKey = (repo, number) => `${repo.toLowerCase()}#${number}`;
  const prKeyOf = (urlText) => { const m = PR_RE.exec(urlText || ""); return m ? prKey(m[1], m[2]) : ""; };
  const TRASH = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.6 9h6.8L12 4M6.5 6.5v4.5M9.5 6.5v4.5"/></svg>';
  const SVG = (d) => `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const ICON = {
    eye: SVG('<path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>'),
    message: SVG('<path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z"/>'),
    check: SVG('<path d="M3 8.5l3 3 7-7"/>'),
    merge: SVG('<circle cx="4.5" cy="3.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><circle cx="11.5" cy="8" r="1.5"/><path d="M4.5 5v6M4.5 5c0 3.5 7 .5 7 1.5"/>'),
    wrench: SVG('<path d="M10.5 2.5a3 3 0 0 0-3 3.8l-5 5 2.2 2.2 5-5a3 3 0 0 0 3.8-3l-2 2-1.8-.4-.4-1.8z"/>'),
    list: SVG('<path d="M2.5 4.5l1.2 1.2 2-2M2.5 10.5l1.2 1.2 2-2M8 5h5.5M8 11h5.5"/>'),
    diff: SVG('<path d="M5 2.5v6M2 5.5h6M8.5 12h5.5"/>'),
    plus: SVG('<path d="M8 3v10M3 8h10"/>'),
  };
  const ACTION_UI = [
    [(a) => a.act === "ai_review", "message", 4],
    [(a) => a.act === "ready", "check", 7],
    [(a) => a.act === "merge", "merge", 9],
    [(a) => a.label.startsWith("CI"), "wrench", 3],
    [(a) => a.label.startsWith("指摘対応"), "list", 5],
    [(a) => a.label.startsWith("diff HTML"), "diff", 6],
    [(a) => a.label.startsWith("ローカル AI"), "message", 1],
    [(a) => a.label.startsWith("PR 作成"), "plus", 2],
  ];
  const DOC = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 1.8h5l3 3v9.4H4zM9 1.8v3h3M6 8h4M6 10.6h4"/></svg>';
  const prNote = (text) => { notice = text || ""; draw(); };
  const prPost = async (op, body) => {
    try {
      const res = await fetch(`/api/works/${enc(name)}/prs/${op}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) { prNote(res.status === 404 && out.error === "not found" ? "橋が古いようです。再起動すると使えます" : out.error || `失敗しました ${res.status}`); return false; }
      try { parent.postMessage({ type: "bdev-prs-changed" }, "*"); } catch {}
      return true;
    } catch { prNote("橋につながりません"); return false; }
  };
  async function sayToChat(text) {
    try {
      const res = await fetch(`/api/works/${enc(name)}/comments`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) });
      return res.ok;
    } catch { return false; }
  }

  function prAction(item, live, planned, stages) {
    const t = `手順書の PR の項目「${item.title}」(${item.id})`;
    const st = (k) => stages.find((x) => x.key === k)?.state;
    const fin = (v) => v === "done" || v === "skip";
    const chat = (label, text) => ({ label, chat: text });
    if (planned) {
      if (!fin(st("impl"))) return null;
      if (!fin(st("rabbit"))) return chat("ローカル AI レビューを頼む", `${t} の、ローカルでの AI レビューをしてください。CodeRabbit CLI があれば使い、指摘に対応してください。終わったら bdev-timeline stage ${item.id} rabbit done で印を付けてください。`);
      return chat("PR 作成を頼む", `${t} の PR を作ってください。draft で作り、作ったら URL を手順書に紐づけてください。`);
    }
    if (!live) return null;
    const url = item.pr;
    if (stages[3].state === "fail") return chat("CI の修正を頼む", `PR ${url} の CI が失敗しているか、競合しています。原因を調べて直してください。`);
    const ai = stages[4].state;
    const fix = stages[5].state;
    if (ai === "todo" || ai === "now") return { label: "@coderabbitai review を投稿", act: "ai_review", confirm: ["コメントを投稿しますか", "PR に「@coderabbitai review」を投稿します。", "投稿する"] };
    if (ai === "run") return null;
    if (fix === "fail") return chat("指摘対応を頼む", `PR ${url} の未解決の指摘に、対応してください。`);
    if (fix === "run") return null;
    if (!fin(st("self"))) return chat("diff HTML を頼む", `${t} の差分を、私がレビューするための diff HTML にしてください。`);
    if (live.draft) return { label: "Ready にする", act: "ready", confirm: ["Ready にしますか", `draft を外して、Ready for review にします。${reviewers.list().length ? `レビュアー: ${reviewers.list().join("、")}` : "レビュアーは未設定です。付けずに Ready にします。"}`, "Ready にする"] };
    if (stages[8].state === "fail") return chat("指摘対応を頼む", `PR ${url} の未解決の指摘に、対応してください。`);
    if (stages[8].state === "done" && live.ci.state === "SUCCESS" && live.mergeable === "MERGEABLE") return { label: "マージ", act: "merge", confirm: ["マージしますか", `「${item.title}」の PR をマージします。`, "マージする"] };
    return null;
  }
  let prMap = new Map();
  let prMeta = { stale: true, checked: "", error: null };
  let prSig = "";
  let docReady = false;

  async function loadPrs() {
    try {
      const res = await fetch(`/api/works/${enc(name)}/prs`);
      if (!res.ok) return;
      const { prs, fetched, error } = await res.json();
      const fetchedAt = fetched ? new Date(fetched.replace(/([+-]\d\d)(\d\d)$/, "$1:$2")).getTime() : 0;
      prMeta = {
        stale: !fetchedAt || Date.now() - fetchedAt > 5 * 60 * 1000 || Boolean(error),
        checked: fetchedAt ? `最終同期 ${new Date(fetchedAt).toLocaleTimeString("ja-JP", { hour12: false })}` : "まだ同期できていません",
        error,
      };
      prMap = new Map(prs.map((p) => [prKey(p.repo, p.number), p]));
      const sig = JSON.stringify([prs, prMeta.stale, prMeta.checked]);
      if (sig !== prSig) { prSig = sig; draw(); }
    } catch {}
  }

  function renderPrItem(item) {
    const edit = (fields) => send([{ op: "set", id: item.id, item_rev: item.rev, fields }]);
    const key = prKeyOf(item.pr);
    const planned = !item.pr;
    const p = prMap.get(key);
    const live = p && !p.stub ? p : null;
    const merged = Boolean(p && p.stub && p.merged);
    const shut = Boolean(p && p.stub && p.closed);
    const MERGED_PR = { ci: { state: "SUCCESS", pending: 0, failed: [] }, unresolved: 0, decision: "APPROVED", draft: false, merged: true, self_reviewed: true, ai: { reviewed: true } };
    const stages = live ? prStages(live, item.stages) : merged ? prStages(MERGED_PR, item.stages) : planned ? prStages(null, item.stages) : [];
    const tone2 = merged ? "done" : !live ? "todo" : stages.some((s) => s.state === "fail") ? "blocked" : stages.every((s) => s.state === "done") ? "done" : "doing";
    const handle = tag("span", { className: "grip", textContent: "⠿", title: "ドラッグで並べ替え", draggable: true });
    const found = PR_RE.exec(item.pr || "");
    const title = planned ? tag("span", { className: "tt", textContent: item.title }) : tag("a", { className: "tt pt", href: found ? `https://github.com/${found[1]}/pull/${found[2]}` : "#", target: "_blank", rel: "noopener", textContent: ((merged || shut) && p.title) || (live && live.title) || item.title });
    if (!planned) title.prepend(tag("small", { textContent: found ? `${found[1].split("/").pop()} #${found[2]}` : "" }));
    if (found) title.addEventListener("click", (e) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      const w = window.open(title.href, `pr-${found[1].replace("/", "-")}-${found[2]}`);
      if (w) w.focus();
    });
    const bits = [];
    if (live) {
      if (live.ci.failed.length) bits.push(`CI 失敗: ${live.ci.failed.map((f) => f.name).join("、")}`);
      if (live.unresolved > 0) bits.push(live.actionable === 0 ? `未解決 ${live.unresolved}、相手の返信待ち` : `未解決 ${live.unresolved}`);
    } else if (!planned && !merged && !shut) bits.push("橋がまだ取得できていません。自分が author の open な PR だけ取得できます");
    const action = prAction(item, live, planned, stages);
    const watching = Boolean(live && live.watching);
    const iconButton = (className, label, icon, onClick) => {
      const b = tag("button", { className, title: label, type: "button" });
      b.innerHTML = icon;
      b.addEventListener("click", onClick);
      return b;
    };
    const watchState = watching ? (prMeta.stale ? " stale" : " on") : "";
    const watchTitle = watching ? (prMeta.stale ? `監視が止まっています。${prMeta.error || "橋が GitHub を取りに行けていません。手順書の上の最終同期を見てください"}。押すと監視をやめます` : "監視中。変化があったとき、この作業の会話へ伝えています。押すと監視をやめます") : "監視を開始する。CI、コメント、判定、マージの変化を、この作業の会話へ伝えます";
    const watchButton = live ? iconButton(`k-btn ghost icon sm watch${watchState}`, watchTitle, ICON.eye, async (e) => { const b = e.currentTarget; b.classList.remove("on", "stale"); if (!watching) b.classList.add("on"); b.disabled = true; await prPost("watch", { repo: live.repo, number: live.number, on: !watching }); loadPrs(); }) : null;
    const removeButton = iconButton("k-btn ghost icon sm", "手順書から外す", TRASH, async () => {
      if (!(await ask("外しますか", `「${item.title}」を、この作業の PR から外します。`, "外す"))) return;
      send([{ op: "remove", id: item.id }]);
    });
    const main = tag("div", { className: "main" }, [tag("div", { className: "trow" }, [title, ...(watchButton ? [watchButton] : []), removeButton]), ...(bits.length ? [tag("div", { className: "tmeta", textContent: bits.join(" ・ ") })] : [])]);
    const slot = action ? ACTION_UI.find(([test]) => test(action)) : null;
    const actionButton = () => {
      const b = iconButton("ev act", action.label, ICON[slot[1]], async (e) => {
        e.stopPropagation();
        if (action.act && !(await ask(...action.confirm))) return;
        b.disabled = true;
        if (action.chat) {
          const ok = await sayToChat(action.chat);
          b.title = ok ? "会話に送りました" : "送れませんでした";
          b.classList.toggle("sent", ok);
          b.disabled = ok;
          return;
        }
        if (await prPost("act", { repo: live.repo, number: live.number, action: action.act })) loadPrs();
        else b.disabled = false;
      });
      return b;
    };
    const steps = stages.length ? tag("div", { className: "steps" }, stages.map((st, index) => {
      const node = tag("div", { className: `st ${st.state}${st.key ? " local" : ""}` }, [tag("i"), tag("span", { textContent: st.name })]);
      const evidence = ((item.evidence || {})[st.id] || []).slice(0, 3);
      if (evidence.length) {
        const links = tag("span", { className: "evs" }, evidence.map((file) => {
          const a = tag("a", { className: "ev", href: `./${enc(file)}`, target: "_blank", title: file });
          a.innerHTML = DOC;
          a.addEventListener("click", (e) => e.stopPropagation());
          return a;
        }));
        node.append(links);
      }
      if (slot && slot[2] === index) {
        const holder = node.querySelector(".evs") || node.appendChild(tag("span", { className: "evs" }));
        holder.append(actionButton());
      }
      if (st.key) {
        node.title = "押すと、未着手、作業中、完了、不要の順に変わります。Shift を押しながらで、不要にします";
        node.addEventListener("click", (e) => {
          const now = (item.stages || {})[st.key] || "todo";
          const next = e.shiftKey ? (now === "skip" ? "todo" : "skip") : NEXT[now];
          edit({ stages: { ...(item.stages || {}), [st.key]: next } });
        });
      }
      return node;
    })) : null;
    if (steps) steps.dataset.id = item.id;
    const side = planned ? tag("div", { className: "side" }) : null;
    if (planned) {
      const link = tag("button", { className: "k-btn sm", textContent: "URL を紐づける" });
      link.addEventListener("click", () => {
        const input = tag("input", { className: "k-input", placeholder: "PR の URL を貼って Enter", style: "width:320px" });
        link.replaceWith(input);
        input.focus();
        let done = false;
        const finish = async (commit) => {
          if (done) return;
          done = true;
          const m = PR_RE.exec(input.value);
          if (!commit || !m) { if (commit && input.value.trim()) prNote("GitHub の PR の URL を貼ってください"); else draw(); return; }
          const prUrl = `https://${m[0]}`;
          if (await prPost("add", { url: prUrl })) { await edit({ pr: prUrl }); loadPrs(); }
        };
        input.addEventListener("blur", () => finish(true));
        input.addEventListener("keydown", (e) => {
          if (e.isComposing || e.keyCode === 229) return;
          if (e.key === "Enter") { e.preventDefault(); finish(true); }
          if (e.key === "Escape") finish(false);
        });
      });
      side.append(link);
    }
    const cardTone = merged || shut ? "done" : stages.some((s) => s.state === "fail") ? "attn" : stages.some((s) => s.state === "wait") ? "human" : live && stages.every((s) => s.state === "done" || s.state === "skip") ? "done" : live && stages.some((s) => s.state === "run") ? "run" : "";
    const box = tag("div", { className: `it prit s-${tone2} t-${cardTone}` }, [handle, main, ...(side ? [side] : []), ...(steps ? [steps] : [])]);
    attachDrag(handle, box, item);
    return box;
  }

  loadPrs();
  reviewers.load();
  setInterval(() => { if (document.visibilityState === "visible") loadPrs(); }, 15000);

  const stepScroll = new Map();

  function draw() {
    const counted = doc.items.filter((i) => i.kind !== "pr");
    const done = counted.filter((i) => i.status === "done").length;
    const view = tag("span", { className: "k-seg sm" }, [["all", "すべて"], ["pr", "PR だけ"]].map(([v, t]) => {
      const b = tag("button", { type: "button", textContent: t, className: (v === "pr") === prOnly ? "on" : "" });
      b.addEventListener("click", () => { prOnly = v === "pr"; try { localStorage.setItem("bdev-tl-pronly", prOnly ? "1" : ""); } catch {} draw(); });
      return b;
    }));
    const nodes = [tag("div", { className: "tlhead" }, [tag("h2", { textContent: "手順書" }), view, Object.assign(tag("span", { className: "note", textContent: counted.length ? `${done} / ${counted.length} 完了` : "" }), counted.length ? { style: `--p: ${Math.round((done / counted.length) * 100)}` } : {}), reviewers.render(), tag("span", { className: `note sync${prMeta.stale ? " stale" : ""}`, textContent: prMeta.checked, title: prMeta.error || "橋が GitHub から PR の状態を取った最後の時刻です。全 PR で共通です" })])];
    if (notice) nodes.push(tag("div", { className: "warn", textContent: notice }));
    if (!doc.items.length) nodes.push(tag("div", { className: "empty", textContent: "手順書はまだありません。claude に頼むか、下の ＋ から足してください" }));
    for (const box of tl.querySelectorAll(".steps")) stepScroll.set(box.dataset.id, box.scrollLeft);
    tl.replaceChildren(...nodes, renderLine());
    for (const box of tl.querySelectorAll(".steps")) {
      if (stepScroll.has(box.dataset.id)) {
        box.scrollLeft = stepScroll.get(box.dataset.id);
        continue;
      }
      const current = box.querySelector(".st.now, .st.run, .st.fail");
      if (current) box.scrollLeft = current.offsetLeft - (box.clientWidth - current.offsetWidth) / 2;
      stepScroll.set(box.dataset.id, box.scrollLeft);
    }
    renderFiles({ list, archived, items: doc.items });
  }

  refresh(true);
  setInterval(() => { if (document.visibilityState === "visible") refresh(false); }, 4000);

  async function loadWork() {
    try {
      const res = await fetch(`/api/works/${enc(name)}`);
      if (res.ok) {
        const work = await res.json();
        title.textContent = work.title;
        document.title = work.title;
        summary.textContent = work.summary;
        list = work.html;
        archived = work.archived || [];
        draw();
        return;
      }
    } catch {}
    title.textContent = name;
  }
  loadWork();
})();
