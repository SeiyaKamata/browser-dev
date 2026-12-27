export const isEditable = (node) => Boolean(node?.closest?.("input, textarea, select, [contenteditable]"));

// space を押してから 1 文字を打つ操作を拾う
export function listenLeader(act) {
  let timer = 0;
  let on = false;
  const end = () => { on = false; clearTimeout(timer); };
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.keyCode === 229 || e.defaultPrevented) return;
    if (e.key === "Escape") return end();
    if (on) {
      e.preventDefault();
      end();
      if (!e.metaKey && !e.ctrlKey && !e.altKey) act(e.key);
      return;
    }
    if (e.key !== " " || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.repeat || isEditable(e.target)) return;
    e.preventDefault();
    if (["BUTTON", "A"].includes(document.activeElement?.tagName)) document.activeElement.blur();
    on = true;
    timer = setTimeout(end, 1500);
  });
  document.addEventListener("keyup", (e) => {
    if (e.key === " " && !isEditable(e.target)) e.preventDefault();
  });
}
