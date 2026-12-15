import { ICON_BG, workEmoji } from "./workicon.js";

function mountIcon(work) {
  if (document.querySelector('link[rel~="icon"]')) return;
  const emoji = workEmoji(work);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="${ICON_BG}"/><text x="32" y="34" font-size="58" text-anchor="middle" dominant-baseline="central">${emoji}</text></svg>`;
  document.head.append(Object.assign(document.createElement("link"), { rel: "icon", href: `data:image/svg+xml,${encodeURIComponent(svg)}` }));
}

export function mountBreadcrumb(ctx) {
  const { rest, isIndex } = ctx;
  if (rest.length < 2) return;
  const dirs = rest.slice(0, -1);
  const up = dirs.length - 1;
  mountIcon(dirs[0]);
  if (!up && (isIndex || ctx.doc === "work-index-timeline.html")) return;
  const nav = document.createElement("div");
  nav.className = "cm-crumb";
  nav.setAttribute("role", "navigation");
  nav.append(Object.assign(document.createElement("a"), { href: `${"../".repeat(up) || "./"}work-index-timeline.html`, textContent: "← タイムラインに戻る" }));
  document.body.prepend(nav);
}
