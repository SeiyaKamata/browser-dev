(async () => {
  const parts = decodeURIComponent(location.pathname).split("/").filter(Boolean);
  const at = parts.indexOf("_work");
  const name = at >= 0 ? parts[at + 1] : parts[parts.length - 2];
  const enc = encodeURIComponent;
  const title = document.getElementById("title");
  const summary = document.getElementById("summary");
  const files = document.getElementById("files");
  title.textContent = name;
  document.title = name;

  const KINDS = [
    [/^plan/, "計画", 0],
    [/review|差分/, "レビュー", 1],
    [/^qa/, "QA", 2],
  ];
  const kindOf = (file) => KINDS.find(([re]) => re.test(file)) || [null, "ドキュメント", 9];
  const when = (ms) => {
    const d = new Date(ms);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };


  const tl = document.getElementById("tl");
  const STATUS = [["todo", "未着手"], ["doing", "作業中"], ["done", "完了"], ["blocked", "止まり"]];
  const KIND_ADD = [["step", "手順"], ["pr", "PR"]];
  let list = [];
  let doc = { rev: -1, items: [] };
  let notice = "";
  const tag = (t, props, kids = []) => { const n = Object.assign(document.createElement(t), props || {}); n.append(...kids); return n; };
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

  function ask(title, text, okLabel) {
    return new Promise((resolve) => {
      const cancel = tag("button", { className: "k-btn", textContent: "やめる" });
      const ok = tag("button", { className: "k-btn danger", textContent: okLabel });
      const back = tag("div", { className: "k-modal-back" }, [tag("div", { className: "k-modal", role: "dialog" }, [tag("h3", { textContent: title }), tag("p", { textContent: text }), tag("div", { className: "k-modal-acts" }, [cancel, ok])])]);
      const close = (v) => { document.removeEventListener("keydown", onKey, true); back.remove(); resolve(v); };
      const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(false); } };
      document.addEventListener("keydown", onKey, true);
      back.addEventListener("click", (e) => { if (e.target === back) close(false); });
      cancel.addEventListener("click", () => close(false));
      ok.addEventListener("click", () => close(true));
      document.body.append(back);
      cancel.focus();
    });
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

  const BOX = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3.5h12v3H2zM3 6.5V13h10V6.5M6.5 9.5h3"/></svg>';
  let archived = [];
  async function archivePost(names, restore) {
    try {
      const res = await fetch(`/api/works/${enc(name)}/archive`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ names, restore }) });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) { prNote(res.status === 404 && out.error === "not found" ? "橋が古いようです。再起動すると使えます" : out.error || `失敗しました ${res.status}`); return; }
      notice = "";
      await loadWork();
    } catch { prNote("橋につながりません"); }
  }
  const WARN = "ほかの HTML から、このファイルへのリンクがあると、切れます。コメントは、戻すまで、場所が見つからない扱いになります。";

  function renderFiles() {
    const linked = new Set(doc.items.flatMap((i) => [...(i.files || []), ...Object.values(i.evidence || {}).flat()]));
    const rest = list.filter((f) => !linked.has(f.name)).sort((a, b) => kindOf(a.name)[2] - kindOf(b.name)[2] || b.mtime - a.mtime);
    const nodes = [];
    if (rest.length) {
      const all = tag("button", { className: "k-btn ghost sm", textContent: "まとめてアーカイブ" });
      all.addEventListener("click", async () => { if (await ask("アーカイブしますか", `${rest.length} 件の成果物を、アーカイブに移します。${WARN}`, "アーカイブする")) archivePost(rest.map((f) => f.name), false); });
      nodes.push(tag("h2", { className: "fhead" }, [tag("span", { textContent: "手順に紐づいていない成果物" }), all]));
    }
    for (const f of rest) {
      const meta = tag("div", { className: "meta" }, [tag("span", { textContent: when(f.mtime) })]);
      if (f.open) meta.append(tag("span", { className: "badge", textContent: `未返信 ${f.open}` }));
      else if (f.comments) meta.append(tag("span", { textContent: `コメント ${f.comments}` }));
      const arch = tag("button", { className: "k-btn ghost icon sm arch", title: "アーカイブする" });
      arch.innerHTML = BOX;
      arch.addEventListener("click", async (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (await ask("アーカイブしますか", `「${f.title || f.name}」を、アーカイブに移します。${WARN}`, "アーカイブする")) archivePost([f.name], false);
      });
      meta.append(arch);
      nodes.push(tag("a", { className: "card", href: `./${enc(f.name)}` }, [tag("span", { className: "kind", textContent: kindOf(f.name)[1] }), tag("span", { className: "name", textContent: f.title || f.name }), tag("span", { className: "file", textContent: f.name }), meta]));
    }
    if (archived.length) {
      const rows = archived.map((a) => {
        const back = tag("button", { className: "k-btn sm", textContent: "戻す" });
        back.addEventListener("click", () => archivePost([a.name], true));
        return tag("div", { className: "arow" }, [tag("span", { className: "an", textContent: a.title || a.name }), tag("span", { className: "af", textContent: a.name }), back]);
      });
      nodes.push(tag("details", { className: "archived" }, [tag("summary", { textContent: `アーカイブ (${archived.length})` }), ...rows]));
    }
    files.replaceChildren(...nodes);
  }

  const prAgo = (iso) => {
    const sec = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (sec < 90) return "たった今";
    if (sec < 5400) return `${Math.round(sec / 60)} 分前`;
    if (sec < 129600) return `${Math.round(sec / 3600)} 時間前`;
    return `${Math.round(sec / 86400)} 日前`;
  };
  const actionableOf = (p) => (p.actionable ?? p.unresolved);
  const prState = (p) => {
    if (p.ci.pending > 0 || p.ci.state === "PENDING") return ["CI 実行中", "accent"];
    if (p.ci.failed.length || p.ci.state === "FAILURE" || p.ci.state === "ERROR" || p.mergeable === "CONFLICTING") return ["要修正", "danger"];
    if (actionableOf(p) > 0 || p.decision === "CHANGES_REQUESTED") return ["指摘対応", "danger"];
    if (p.unresolved > 0) return ["再レビュー待ち", ""];
    if (p.draft) return ["draft", ""];
    if (p.decision === "APPROVED") return ["approve 済み", "ok"];
    return ["レビュー待ち", ""];
  };
  const PR_RE = /github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)/;
  const prKey = (repo, number) => `${repo.toLowerCase()}#${number}`;
  const prKeyOf = (urlText) => { const m = PR_RE.exec(urlText || ""); return m ? prKey(m[1], m[2]) : ""; };
  const TRASH = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.6 9h6.8L12 4M6.5 6.5v4.5M9.5 6.5v4.5"/></svg>';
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
  const STAGES = ["実装", "ローカル AI レビュー", "PR 作成", "CI", "AI レビュー", "指摘対応", "自分のレビュー", "Ready", "承認", "マージ済み"];
  const LOCAL = ["impl", "rabbit", "", "", "", "", "self", "", "", ""];
  const STAGE_IDS = ["impl", "rabbit", "create", "ci", "ai", "fix", "self", "ready", "approval", "merged"];
  const NEXT = { todo: "doing", doing: "done", done: "skip", skip: "todo" };
  function prStages(p, local = {}) {
    const mark = (key, auto) => {
      const v = local[key] || "todo";
      if (v === "skip") return "skip";
      if (v === "done" || auto) return "done";
      return v === "doing" ? "run" : "todo";
    };
    const ci = p ? p.ci || {} : {};
    const ciFail = ci.failed?.length || ci.state === "FAILURE" || ci.state === "ERROR" || Boolean(p && p.mergeable === "CONFLICTING");
    const ciRun = ci.pending > 0 || ci.state === "PENDING";
    let ai = "todo";
    if (p) ai = p.ai?.reviewed ? "done" : p.ai?.sent ? "run" : "todo";
    let fix = "todo";
    if (p) fix = p.merged ? "done" : ai === "todo" || ai === "run" ? "todo" : p.draft && actionableOf(p) > 0 ? "fail" : "done";
    let approval = "todo";
    if (p && p.merged) approval = "done";
    else if (p && !p.draft) approval = p.decision === "APPROVED" ? "done" : p.decision === "CHANGES_REQUESTED" || actionableOf(p) > 0 ? "fail" : "wait";
    const states = [
      mark("impl", Boolean(p)),
      mark("rabbit", Boolean(p && p.merged)),
      p ? "done" : "todo",
      !p ? "todo" : ciFail ? "fail" : ciRun ? "run" : ci.state === "SUCCESS" ? "done" : "todo",
      ai,
      fix,
      mark("self", Boolean(p && p.self_reviewed)),
      !p ? "todo" : p.draft ? "todo" : "done",
      approval,
      p && p.merged ? "done" : "todo",
    ];
    const from = p ? 2 : 0;
    const first = states.findIndex((x, i) => i >= from && (x === "todo" || x === "run"));
    return STAGES.map((name, i) => ({ name, id: STAGE_IDS[i], key: LOCAL[i] || "", state: states[i] === "todo" && i === first ? "now" : states[i] }));
  }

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
    if (live.draft) return { label: "Ready にする", act: "ready", confirm: ["Ready にしますか", `draft を外して、Ready for review にします。${reviewers.length ? `レビュアー: ${reviewers.join("、")}` : "レビュアーは未設定です。付けずに Ready にします。"}`, "Ready にする"] };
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
        checked: fetchedAt ? `確認 ${prAgo(new Date(fetchedAt).toISOString())}` : "まだ確認できていません",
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
    const [label, tone] = planned ? ["未作成", ""] : merged ? ["マージ済み", "ok"] : shut ? ["閉じた", ""] : live ? prState(live) : ["未取得", ""];
    const stages = live ? prStages(live, item.stages) : merged ? prStages(MERGED_PR, item.stages) : planned ? prStages(null, item.stages) : [];
    const tone2 = merged ? "done" : !live ? "todo" : stages.some((s) => s.state === "fail") ? "blocked" : stages.every((s) => s.state === "done") ? "done" : "doing";
    const handle = tag("span", { className: "grip", textContent: "⠿", title: "ドラッグで並べ替え", draggable: true });
    const found = PR_RE.exec(item.pr || "");
    const title = planned ? tag("span", { className: "tt", textContent: item.title }) : tag("a", { className: "tt pt", href: found ? `https://github.com/${found[1]}/pull/${found[2]}` : "#", target: "_blank", rel: "noopener", textContent: ((merged || shut) && p.title) || (live && live.title) || item.title }, [tag("small", { textContent: found ? `${found[1].split("/").pop()} #${found[2]}` : "" })]);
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
      bits.push(`更新 ${prAgo(live.updated)}`);
    } else if (!planned && !merged && !shut) bits.push("橋がまだ取得できていません。自分が author の open な PR だけ取得できます");
    const main = tag("div", { className: "main" }, [tag("div", { className: "trow" }, [title]), ...(bits.length ? [tag("div", { className: "tmeta", textContent: bits.join(" ・ ") })] : [])]);
    const steps = stages.length ? tag("div", { className: "steps" }, stages.map((st) => {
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
    const side = tag("div", { className: "side" });
    const action = prAction(item, live, planned, stages);
    if (action) {
      const go = tag("button", { className: `k-btn sm primary`, textContent: action.label, title: action.chat ? "この作業の会話に、依頼を送ります" : "GitHub に反映します" });
      go.addEventListener("click", async () => {
        if (action.act && !(await ask(...action.confirm))) return;
        go.disabled = true;
        if (action.chat) {
          const ok = await sayToChat(action.chat);
          go.textContent = ok ? "会話に送りました" : "送れませんでした";
          return;
        }
        if (await prPost("act", { repo: live.repo, number: live.number, action: action.act })) loadPrs();
        else go.disabled = false;
      });
      side.append(go);
    }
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
    const watching = Boolean(live && live.watching);
    if (watching) side.append(prMeta.stale ? tag("span", { className: "k-chip danger", textContent: `監視が止まっています ・ ${prMeta.checked}`, title: prMeta.error || "橋が GitHub を取りに行けていません" }) : tag("span", { className: "k-chip ok", textContent: `監視中 ・ ${prMeta.checked}`, title: "橋が取りに行った最後の時刻です。数字が進んでいれば見張りは生きています" }));
    if (live) {
      const btn = tag("button", { className: "k-btn sm", textContent: watching ? "監視をやめる" : "監視を開始", title: watching ? "変化があったとき、この作業の会話へ伝えるのをやめる" : "CI、コメント、判定、マージの変化を、この作業の会話へ伝える" });
      btn.addEventListener("click", async () => { btn.disabled = true; await prPost("watch", { repo: live.repo, number: live.number, on: !watching }); loadPrs(); });
      side.append(btn);
    }
    const del = tag("button", { className: "k-btn ghost icon sm", title: "手順書から外す" });
    del.innerHTML = TRASH;
    del.addEventListener("click", async () => {
      if (!(await ask("外しますか", `「${item.title}」を、この作業の PR から外します。`, "外す"))) return;
      send([{ op: "remove", id: item.id }]);
    });
    side.append(tag("span", { className: "acts" }, [del]));
    const cardTone = merged || shut ? "done" : stages.some((s) => s.state === "fail") ? "attn" : stages.some((s) => s.state === "wait") ? "human" : live && stages.every((s) => s.state === "done" || s.state === "skip") ? "done" : live && stages.some((s) => s.state === "run") ? "run" : "";
    const box = tag("div", { className: `it prit s-${tone2} t-${cardTone}` }, [handle, tag("span", { className: `k-chip ${tone}`, textContent: label }), main, side, ...(steps ? [steps] : [])]);
    attachDrag(handle, box, item);
    return box;
  }

  loadPrs();
  loadReviewers();
  setInterval(() => { if (document.visibilityState === "visible") loadPrs(); }, 15000);

  let reviewers = [];
  let candidates = [];
  let rvOpen = false;
  let rvQuery = "";
  let rvFocus = false;
  const FAVORITE_COUNT = 4;

  async function loadReviewers() {
    try {
      const res = await fetch(`/api/works/${enc(name)}/reviewers`);
      if (!res.ok) return;
      const out = await res.json();
      reviewers = out.reviewers || [];
      candidates = out.candidates || [];
      draw();
    } catch {}
  }

  async function saveReviewers(next) {
    try {
      const res = await fetch(`/api/works/${enc(name)}/reviewers`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ reviewers: next }) });
      if (!res.ok) { notice = "レビュアーを保存できませんでした"; draw(); return; }
      reviewers = (await res.json()).reviewers;
    } catch { notice = "橋につながりません"; }
    draw();
  }

  function renderReviewers() {
    const box = tag("div", { className: "rv" }, [tag("span", { className: "lbl", textContent: "レビュアー" })]);
    for (const login of reviewers) {
      const chip = tag("button", { type: "button", className: "rc on x", textContent: login, title: "外す" });
      chip.addEventListener("click", () => saveReviewers(reviewers.filter((x) => x !== login)));
      box.append(chip);
    }
    if (!reviewers.length) box.append(tag("span", { className: "none", textContent: "未設定" }));
    const add = tag("button", { type: "button", className: "add", textContent: "＋ 追加" });
    add.addEventListener("click", (e) => { e.stopPropagation(); rvOpen = !rvOpen; rvQuery = ""; rvFocus = rvOpen; draw(); });
    box.append(add);
    if (!rvOpen) return box;
    const menu = tag("div", { className: "menu" });
    menu.addEventListener("click", (e) => e.stopPropagation());
    if (!candidates.length) {
      menu.append(tag("div", { className: "none", textContent: "候補がありません。~/.local/state/browser-dev/settings.json の reviewers に書くと出ます" }));
    } else {
      const chips = tag("div", { className: "chips" }, candidates.slice(0, FAVORITE_COUNT).map((login) => {
        const on = reviewers.includes(login);
        const b = tag("button", { type: "button", className: `rc${on ? " on" : ""}`, textContent: login });
        b.addEventListener("click", () => saveReviewers(on ? reviewers.filter((x) => x !== login) : [...reviewers, login]));
        return b;
      }));
      const input = tag("input", { type: "text", placeholder: "ほかの人を探す。名前の一部を入力", value: rvQuery });
      const hits = tag("div", { className: "hits" });
      const drawHits = () => {
        const q = rvQuery.trim().toLowerCase();
        hits.replaceChildren();
        hits.hidden = !q;
        if (!q) return;
        const found = candidates.filter((x) => x.toLowerCase().includes(q) && !reviewers.includes(x));
        if (!found.length) { hits.append(tag("div", { className: "nohit", textContent: "該当する人がいません" })); return; }
        for (const login of found) {
          const b = tag("button", { type: "button", textContent: login });
          b.addEventListener("click", () => { rvQuery = ""; saveReviewers([...reviewers, login]); });
          hits.append(b);
        }
      };
      input.addEventListener("input", () => { rvQuery = input.value; drawHits(); });
      input.addEventListener("focus", () => { rvFocus = true; });
      input.addEventListener("blur", () => { rvFocus = false; });
      menu.append(chips, input, hits);
      drawHits();
      if (rvFocus) setTimeout(() => { input.focus(); input.setSelectionRange(input.value.length, input.value.length); }, 0);
    }
    box.append(menu);
    return box;
  }

  document.addEventListener("click", () => { if (rvOpen) { rvOpen = false; rvQuery = ""; draw(); } });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && rvOpen) { rvOpen = false; rvQuery = ""; draw(); } });

  const stepScroll = new Map();

  function draw() {
    const counted = doc.items.filter((i) => i.kind !== "pr");
    const done = counted.filter((i) => i.status === "done").length;
    const view = tag("span", { className: "k-seg sm" }, [["all", "すべて"], ["pr", "PR だけ"]].map(([v, t]) => {
      const b = tag("button", { type: "button", textContent: t, className: (v === "pr") === prOnly ? "on" : "" });
      b.addEventListener("click", () => { prOnly = v === "pr"; try { localStorage.setItem("bdev-tl-pronly", prOnly ? "1" : ""); } catch {} draw(); });
      return b;
    }));
    const nodes = [tag("div", { className: "tlhead" }, [tag("h2", { textContent: "手順書" }), view, Object.assign(tag("span", { className: "note", textContent: counted.length ? `${done} / ${counted.length} 完了` : "" }), counted.length ? { style: `--p: ${Math.round((done / counted.length) * 100)}` } : {}), renderReviewers()])];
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
    renderFiles();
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
      }
    } catch {}
  }
  loadWork();
})();
