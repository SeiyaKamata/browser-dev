import { el as tag } from "../dom.js";
import { ask } from "./ask.js";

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

// 手順に紐づいていない成果物と、アーカイブの一覧。reload は作業の情報を読み直す
export function createFileList({ node, name, reload, warn }) {
  const enc = encodeURIComponent;
  const BOX = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3.5h12v3H2zM3 6.5V13h10V6.5M6.5 9.5h3"/></svg>';
  async function archivePost(names, restore) {
    try {
      const res = await fetch(`/api/works/${enc(name)}/archive`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ names, restore }) });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) { warn(res.status === 404 && out.error === "not found" ? "橋が古いようです。再起動すると使えます" : out.error || `失敗しました ${res.status}`); return; }
      await reload();
    } catch { warn("橋につながりません"); }
  }
  const WARN = "ほかの HTML から、このファイルへのリンクがあると、切れます。コメントは、戻すまで、場所が見つからない扱いになります。";

  return function render({ list, archived, items }) {
    const linked = new Set(items.flatMap((i) => [...(i.files || []), ...Object.values(i.evidence || {}).flat()]));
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
    node.replaceChildren(...nodes);
  }
}
