import { el } from "./dom.js";
import { pastedImages, prepareImage, saveImages } from "./images.js";

export function createComposer({ work, placeholder, submit, onChange = () => {}, beforeKey = () => false }) {
  const area = el("textarea", { rows: 1, placeholder });
  const send = el("button", { className: "send", type: "button", textContent: "送信" });
  const attach = el("button", { className: "attach", type: "button", textContent: "📎", title: "画像を添付する。貼り付けとドラッグ&ドロップもできます" });
  const picker = el("input", { type: "file", accept: "image/*", multiple: true, hidden: true });
  const strip = el("div", { className: "strip" });
  const node = el("div", { className: "composer-body" }, [strip, el("div", { className: "composer-row" }, [area, attach, send]), picker]);
  const images = [];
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

  area.addEventListener("input", fit);
  area.addEventListener("keydown", (e) => {
    if (beforeKey(e)) return;
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    send.click();
  });

  send.addEventListener("click", () => {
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
  });

  return { node, area, fit, pending, focus: () => area.focus() };
}
