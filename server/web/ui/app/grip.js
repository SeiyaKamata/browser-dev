import { el } from "../dom.js";

export function createGrip({ id, drag, done, reset }) {
  const grip = el("div", { className: "grip", role: "separator", ariaOrientation: "vertical", title: "ドラッグで幅を変える。ダブルクリックで元に戻す" });
  if (id) grip.id = id;
  grip.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    grip.classList.add("dragging");
    document.body.classList.add("resizing");
  });
  grip.addEventListener("pointermove", (e) => {
    if (grip.hasPointerCapture(e.pointerId)) drag(e.clientX);
  });
  const finish = (e) => {
    if (!grip.hasPointerCapture(e.pointerId)) return;
    grip.releasePointerCapture(e.pointerId);
    grip.classList.remove("dragging");
    document.body.classList.remove("resizing");
    done();
  };
  grip.addEventListener("pointerup", finish);
  grip.addEventListener("pointercancel", finish);
  grip.addEventListener("dblclick", reset);
  return grip;
}
