import { createGrip } from "./grip.js";

const SIDE_KEY = "bdev-side-hidden";

export function setSideHidden(hidden) {
  document.body.classList.toggle("side-hidden", hidden);
  try { localStorage.setItem(SIDE_KEY, hidden ? "1" : ""); } catch {}
}
try { setSideHidden(localStorage.getItem(SIDE_KEY) === "1"); } catch {}

const WIDTH_KEY = "bdev-side-width";
const MIN_SIDE = 200;
const MAX_SIDE = 480;
const clampSide = (px) => Math.min(MAX_SIDE, Math.max(MIN_SIDE, Math.round(px)));

function setSideWidth(px) {
  if (px == null) {
    document.documentElement.style.removeProperty("--side-w");
    try { localStorage.removeItem(WIDTH_KEY); } catch {}
    return;
  }
  document.documentElement.style.setProperty("--side-w", `${clampSide(px)}px`);
}
try {
  const saved = Number(localStorage.getItem(WIDTH_KEY));
  if (saved) setSideWidth(saved);
} catch {}

export function createSideGrip(side) {
  side.after(createGrip({
    id: "side-grip",
    drag: (x) => setSideWidth(x - side.getBoundingClientRect().left),
    done: () => { try { localStorage.setItem(WIDTH_KEY, String(Math.round(side.getBoundingClientRect().width))); } catch {} },
    reset: () => setSideWidth(null),
  }));
}
