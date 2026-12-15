const EMOJIS = ["🦊", "🐼", "🐸", "🐧", "🦉", "🐙", "🐢", "🦄", "🐝", "🦋", "🍎", "🍋", "🍇", "🍑", "🥝", "🍒", "🌵", "🍄", "🌻", "⭐", "🔥", "🌈", "🚀", "🎲", "🐶", "🐱", "🐭", "🐹", "🐰", "🐻", "🐨", "🐯", "🦁", "🐮", "🐷", "🐵"];
const hash = (s) => [...s].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

async function repoOf(up) {
  try {
    const res = await fetch(`${"../".repeat(up) || "./"}work.jsonc`, { cache: "no-store" });
    return String((await res.json()).repo || "");
  } catch {
    return "";
  }
}

async function mountIcon(work, up) {
  if (document.querySelector('link[rel~="icon"]')) return;
  const repo = await repoOf(up);
  const color = repo ? `hsl(${hash(repo) % 360} 60% 45%)` : "#94a3b8";
  const emoji = EMOJIS[hash(work) % EMOJIS.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="${color}"/><text x="32" y="34" font-size="58" text-anchor="middle" dominant-baseline="central">${emoji}</text></svg>`;
  document.head.append(Object.assign(document.createElement("link"), { rel: "icon", href: `data:image/svg+xml,${encodeURIComponent(svg)}` }));
}

export function mountBreadcrumb(ctx) {
  const { rest, isIndex } = ctx;
  if (rest.length < 2) return;
  const dirs = rest.slice(0, -1);
  const up = dirs.length - 1;
  mountIcon(dirs[0], up);
  if (!up && (isIndex || ctx.doc === "work-index-timeline.html")) return;
  const nav = document.createElement("div");
  nav.className = "cm-crumb";
  nav.setAttribute("role", "navigation");
  nav.append(Object.assign(document.createElement("a"), { href: `${"../".repeat(up) || "./"}work-index-timeline.html`, textContent: "← タイムラインに戻る" }));
  document.body.prepend(nav);
}
