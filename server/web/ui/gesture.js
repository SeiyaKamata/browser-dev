// 会話の画面と成果物の枠で、横のスワイプの判定をそろえる
const SLOP = 10;
const RATIO = 1.5;
const FLICK_MS = 300;
const FLICK_MIN = 70;

// 指の動きが小さいうちは、向きを決めない
export const tooSmall = (dx, dy) => Math.abs(dx) < SLOP && Math.abs(dy) < SLOP;
export const sideways = (dx, dy) => Math.abs(dx) >= Math.abs(dy) * RATIO;
export const quick = (ms) => ms < FLICK_MS;
export const flicked = (isQuick, distance) => isQuick && distance > FLICK_MIN;

export function scrollsSideways(node, root = null) {
  for (let n = node; n instanceof Element && n !== root; n = n.parentElement) {
    if (n.scrollWidth > n.clientWidth && ["auto", "scroll"].includes(getComputedStyle(n).overflowX)) return true;
  }
  return false;
}
