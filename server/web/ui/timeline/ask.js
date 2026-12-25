import { el as tag } from "../dom.js";

export function ask(title, text, okLabel) {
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
