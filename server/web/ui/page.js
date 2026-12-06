import { ROOT } from "./api.js";

export function pageContext() {
  const parts = decodeURIComponent(location.pathname).split("/").filter(Boolean);
  const at = parts.indexOf("_work");
  const rest = at < 0 ? [] : parts.slice(at + 1);
  const doc = rest[rest.length - 1] || "";
  const isIndex = doc === "index.html";
  return {
    work: rest.length >= 2 ? rest[0] : ROOT,
    fileKey: rest.length >= 2 ? rest.slice(1).join("/") : doc,
    doc,
    isIndex,
    isTop: rest.length < 2,
    canChat: !isIndex && rest.length === 2,
    rest,
  };
}
