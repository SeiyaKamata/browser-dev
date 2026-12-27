import { el } from "../dom.js";

// 見出しの「⋯」で開く、スマホのメニュー
export function createMobileSheet({ button, pageUrl, target, rows, onRename }) {
  const sheet = el("div", { className: "msheet", hidden: true }, [
    el("div", { className: "mback-drop" }),
    el("div", { className: "mpanel" }, [
      el("button", { type: "button", className: "mrow mrename", textContent: "題名を直す" }),
      ...rows,
      el("a", { className: "mrow", textContent: "別タブで開く", href: pageUrl(), target }),
    ]),
  ]);
  const setSheet = (open) => { sheet.hidden = !open; };
  button.addEventListener("click", () => setSheet(sheet.hidden));
  sheet.querySelector(".mback-drop").addEventListener("click", () => setSheet(false));
  sheet.querySelector(".mrename").addEventListener("click", () => { setSheet(false); onRename(); });
  const link = sheet.querySelector("a");
  link.addEventListener("click", () => { link.href = pageUrl(); setSheet(false); });
  return sheet;
}
