const REPO_PATTERN = /^\d{8}_\d{4}_([^_]+)_/;
const EMOJIS = ["🦊", "🐼", "🐸", "🐧", "🦉", "🐙", "🐢", "🦄", "🐝", "🦋", "🍎", "🍋", "🍇", "🍑", "🥝", "🍒", "🌵", "🍄", "🌻", "⭐", "🔥", "🌈", "🚀", "🎲", "🐶", "🐱", "🐭", "🐹", "🐰", "🐻", "🐨", "🐯", "🦁", "🐮", "🐷", "🐵"];
const hash = (s) => [...s].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

function mountIcon(work) {
  if (document.querySelector('link[rel~="icon"]')) return;
  const repo = (work.match(REPO_PATTERN) || [])[1] || "";
  const color = repo ? `hsl(${hash(repo) % 360} 60% 45%)` : "#94a3b8";
  const emoji = EMOJIS[hash(work) % EMOJIS.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="${color}"/><text x="32" y="34" font-size="58" text-anchor="middle" dominant-baseline="central">${emoji}</text></svg>`;
  document.head.append(Object.assign(document.createElement("link"), { rel: "icon", href: `data:image/svg+xml,${encodeURIComponent(svg)}` }));
}

export function mountBreadcrumb(ctx) {
  const { rest, isIndex } = ctx;
  if (rest.length < 2) return;
  const dirs = rest.slice(0, -1);
  mountIcon(dirs[0]);
  const inStream = dirs.length > 1 && /^\d{2}_/.test(dirs[dirs.length - 1]);
  if (isIndex && !inStream) return;
  const crumbs = [
    ...(isIndex && !inStream ? [] : [["この作業の一覧", `${inStream ? "../" : "./"}index.html`]]),
    [document.title || rest[rest.length - 1], null],
  ];
  const nav = document.createElement("div");
  nav.className = "cm-crumb";
  nav.setAttribute("role", "navigation");
  nav.setAttribute("aria-label", "パンくずリスト");
  crumbs.forEach(([label, href], i) => {
    if (i) nav.append(Object.assign(document.createElement("span"), { className: "sep", textContent: "›" }));
    const node = href
      ? Object.assign(document.createElement("a"), { href, textContent: label })
      : Object.assign(document.createElement("span"), { textContent: label });
    if (!href) node.setAttribute("aria-current", "page");
    nav.append(node);
  });
  document.body.prepend(nav);
}
