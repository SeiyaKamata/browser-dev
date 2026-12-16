import { el } from "../dom.js";

export function createGrip({ id, drag, done, reset }) {
  const grip = el("div", { className: "grip", role: "separator", ariaOrientation: "vertical", title: "ドラッグで幅を変える。ダブルクリックで元に戻す" });
  if (id) grip.id = id;
  let active = false;
  const finish = () => {
    if (!active) return;
    active = false;
    grip.classList.remove("dragging");
    document.body.classList.remove("resizing");
    done();
  };
  grip.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.ctrlKey) return;
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    active = true;
    grip.classList.add("dragging");
    document.body.classList.add("resizing");
  });
  grip.addEventListener("pointermove", (e) => {
    if (!active) return;
    if (e.buttons === 0) finish();
    else drag(e.clientX);
  });
  grip.addEventListener("pointerup", finish);
  grip.addEventListener("pointercancel", finish);
  grip.addEventListener("lostpointercapture", finish);
  grip.addEventListener("dblclick", reset);
  return grip;
}
