import { api } from "../api.js";
import { el } from "../dom.js";

// 会話の見出しの題名。押すと、その場で直せる
export function createTitle(name, f) {
  const titleBox = el("div", { className: "mtitle", textContent: f.title || f.name, title: "クリックで題名を直す" });
  titleBox.addEventListener("click", () => {
    const input = el("input", { type: "text", className: "mtitle-edit", value: f.title || "", maxLength: 80 });
    let done = false;
    const finish = async (save) => {
      if (done) return;
      done = true;
      const next = input.value.trim();
      if (save && next && next !== f.title) {
        try {
          await api.setTitle(name, next);
          f.title = next;
        } catch (e) {
          alert(`題名を保存できませんでした: ${e.message}`);
        }
      }
      input.replaceWith(titleBox);
      titleBox.textContent = f.title || f.name;
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.isComposing) finish(true);
      else if (e.key === "Escape") finish(false);
    });
    input.addEventListener("blur", () => finish(true));
    titleBox.replaceWith(input);
    input.focus();
  });
  return titleBox;
}
