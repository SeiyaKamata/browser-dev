import { el as tag } from "../dom.js";

// 手順書の見出しに出す、レビュアーの選択
export function createReviewers({ name, draw, warn }) {
  const enc = encodeURIComponent;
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
      if (!res.ok) { warn("レビュアーを保存できませんでした"); return; }
      reviewers = (await res.json()).reviewers;
    } catch { warn("橋につながりません"); return; }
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

  return { load: loadReviewers, render: renderReviewers, list: () => reviewers };
}
