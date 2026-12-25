import { api } from "../api.js";
import { el } from "../dom.js";

let skillNames = [];

// 入力欄の / の補完を付けて、入力欄のキーを先に受け取る関数を返す
export function attachSlashMenu({ box, area, fit }) {
  const slashMenu = el("div", { className: "slashmenu", hidden: true });
  box.append(slashMenu);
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
  return (e) => {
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
}
