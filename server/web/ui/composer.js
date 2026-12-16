import { el } from "./dom.js";
import { pastedImages, prepareImage, saveImages } from "./images.js";

const ENTER_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 5v7a3 3 0 0 1-3 3H5"/><path d="m9 11-4 4 4 4"/></svg>';
const STOP_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/></svg>';
const PLUS_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';

const narrow = window.matchMedia("(max-width: 720px)");

export function createComposer({ work, placeholder, submit, onChange = () => {}, beforeKey = () => false, stop = null }) {
  const area = el("textarea", { rows: 1, placeholder });
  const send = el("button", { className: "send", type: "button", title: "送信" });
  const attach = el("button", { className: "attach", type: "button", title: "画像を添付する。貼り付けとドラッグ&ドロップもできます" });
  attach.innerHTML = PLUS_ICON;
  let busy = false;
  const stopping = () => Boolean(stop) && busy && !area.value.trim() && !images.length;
  const drawSend = () => {
    const stopMode = stopping();
    send.innerHTML = stopMode ? STOP_ICON : ENTER_ICON;
    send.title = stopMode ? "処理を止める" : "送信";
    send.classList.toggle("stop", stopMode);
  };
  const picker = el("input", { type: "file", accept: "image/*", multiple: true, hidden: true });
  const strip = el("div", { className: "strip" });
  const images = [];
  const node = el("div", { className: "composer-body" }, [strip, el("div", { className: "composer-row" }, [attach, area, send]), picker]);
  const pending = [];
  let chain = Promise.resolve();

  const fit = () => {
    area.style.height = "auto";
    area.style.height = `${area.scrollHeight + area.offsetHeight - area.clientHeight}px`;
  };

  const drawStrip = () => {
    strip.replaceChildren(...images.map((image) => {
      const remove = el("button", { type: "button", textContent: "×", title: "外す" });
      remove.addEventListener("click", () => {
        URL.revokeObjectURL(image.url);
        images.splice(images.indexOf(image), 1);
        drawStrip();
      });
      return el("div", { className: "thumb" }, [el("img", { src: image.url }), remove]);
    }));
    drawSend();
  };

  const addFiles = async (files) => {
    for (const file of files) {
      if (!file.type.startsWith("image/")) continue;
      try {
        const image = await prepareImage(file);
        image.url = URL.createObjectURL(image.blob);
        images.push(image);
      } catch (e) {
        alert(`画像を読み込めませんでした: ${e.message}`);
      }
    }
    drawStrip();
  };

  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  attach.addEventListener("click", () => picker.click());
  picker.addEventListener("change", () => { addFiles([...picker.files]); picker.value = ""; });
  area.addEventListener("paste", (e) => {
    const files = pastedImages(e.clipboardData);
    if (!files.length) return;
    e.preventDefault();
    addFiles(files);
  });
  node.addEventListener("dragover", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    node.classList.add("dropping");
  });
  node.addEventListener("dragleave", (e) => { if (!node.contains(e.relatedTarget)) node.classList.remove("dropping"); });
  node.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    node.classList.remove("dropping");
    addFiles([...e.dataTransfer.files]);
  });

  area.addEventListener("input", () => { fit(); drawSend(); });
  area.addEventListener("keydown", (e) => {
    if (beforeKey(e)) return;
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229 || narrow.matches) return;
    e.preventDefault();
    submitNow();
  });

  send.addEventListener("click", () => {
    if (stopping()) {
      send.disabled = true;
      Promise.resolve(stop()).catch((e) => alert(`止められませんでした: ${e.message}`)).finally(() => { send.disabled = false; });
      return;
    }
    submitNow();
  });

  function submitNow() {
    const typed = area.value.trim();
    const sending = images.splice(0);
    if (!typed && !sending.length) return;
    const shown = typed + (sending.length ? `${typed ? "\n" : ""}（画像 ${sending.length} 枚を保存中）` : "");
    area.value = "";
    fit();
    drawStrip();
    pending.push(shown);
    onChange();
    chain = chain.then(async () => {
      try {
        const paths = sending.length ? await saveImages(work, sending) : [];
        await submit([typed, ...paths.map((path) => `[画像: ${path}]`)].filter(Boolean).join("\n"));
        sending.forEach((image) => URL.revokeObjectURL(image.url));
      } catch (e) {
        if (!area.value) { area.value = typed; fit(); }
        images.unshift(...sending);
        drawStrip();
        alert(`送信できませんでした: ${e.message}`);
      } finally {
        pending.splice(pending.indexOf(shown), 1);
        onChange();
      }
    });
    drawSend();
  }

  drawSend();
  return { node, area, fit, pending, focus: () => area.focus(), setBusy(next) { busy = next; drawSend(); } };
}
