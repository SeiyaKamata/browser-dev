import { api, urlOfPath } from "./api.js";

const IMG_PATTERN = /\[画像: (\/[^\]\n]+)\]/g;
const IMAGE_EXT = { "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp" };
const MAX_EDGE = 1568;
const KEEP_BYTES = 2000000;

export function openLightbox(src) {
  const close = () => { overlay.remove(); document.removeEventListener("keydown", onKey, true); };
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    close();
  };
  const overlay = Object.assign(document.createElement("div"), { className: "lightbox" });
  overlay.append(Object.assign(document.createElement("img"), { src }));
  overlay.addEventListener("click", close);
  document.addEventListener("keydown", onKey, true);
  document.body.append(overlay);
}

export function imageNodes(text, { onText = (t) => [document.createTextNode(t)] } = {}) {
  const nodes = [];
  let last = 0;
  for (const m of text.matchAll(IMG_PATTERN)) {
    if (m.index > last) nodes.push(...onText(text.slice(last, m.index)));
    const href = urlOfPath(m[1]);
    const link = Object.assign(document.createElement("a"), { className: "shot", href, title: "クリックで拡大" });
    link.append(Object.assign(document.createElement("img"), { src: href, loading: "lazy", alt: m[1].split("/").pop() }));
    link.addEventListener("click", (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      openLightbox(href);
    });
    nodes.push(link);
    last = m.index + m[0].length;
  }
  if (last < text.length) nodes.push(...onText(text.slice(last)));
  return nodes;
}

export async function prepareImage(file) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_EDGE / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size <= KEEP_BYTES && IMAGE_EXT[file.type]) {
    bitmap.close();
    return { blob: file, ext: IMAGE_EXT[file.type] };
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return { blob: await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9)), ext: "jpg" };
}

function toBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

export async function saveImages(work, images) {
  const paths = [];
  for (const image of images) {
    const { path } = await api.attach(work, image.ext === "jpeg" ? "jpg" : image.ext, await toBase64(image.blob));
    paths.push(path);
  }
  return paths;
}

export function pastedImages(clipboard) {
  return [...(clipboard?.files || [])].filter((f) => f.type.startsWith("image/"));
}
