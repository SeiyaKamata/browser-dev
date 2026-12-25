import { api } from "../api.js";
import { el } from "../dom.js";

export function drawPermission(box, name, list) {
  const first = list[0];
  if (!first) { box.replaceChildren(); return; }
  const answer = async (allow) => {
    box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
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
  box.replaceChildren(el("div", { className: "perm" }, [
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
}
