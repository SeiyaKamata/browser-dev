import { narrow } from "../viewport.js";

// iPad は、キーボードを出しても画面の高さを変えない。隠れる分だけ、各列の下の端を縮める。
// 幅の狭い画面は列が 1 つしか出ないので、Safari の動きに任せる
const KEYBOARD_MIN_PX = 120;

const isOpen = () => document.body.classList.contains("kb");

// 指の動く向きに、まだ送れる場所が途中にあるか
function canScroll(node, dx, dy) {
  const vertical = Math.abs(dy) >= Math.abs(dx);
  for (let n = node; n && n !== document.body; n = n.parentElement) {
    const style = getComputedStyle(n);
    if (!/auto|scroll/.test(vertical ? style.overflowY : style.overflowX)) continue;
    const at = vertical ? n.scrollTop : n.scrollLeft;
    const max = vertical ? n.scrollHeight - n.clientHeight : n.scrollWidth - n.clientWidth;
    if ((vertical ? dy : dx) > 0 ? at > 0 : at < max - 1) return true;
  }
  return false;
}

// Safari は、送れない所を指で動かすと画面全体をずらす
function holdPage() {
  let from = null;
  document.addEventListener("touchstart", (e) => {
    from = e.touches[0];
    // 文字の上から動かし始めると touchmove を打ち消せないことがあるので、押した時点で止める
    if (isOpen() && e.cancelable && e.target.closest?.(".opts span")) e.preventDefault();
  }, { passive: false });
  document.addEventListener("touchmove", (e) => {
    if (!isOpen() || !from || e.touches.length !== 1 || !e.cancelable) return;
    const dx = e.touches[0].clientX - from.clientX;
    const dy = e.touches[0].clientY - from.clientY;
    if (!canScroll(e.target, dx, dy)) e.preventDefault();
  }, { passive: false });
}

// 会話の列で入力している間に、キーボードが覆っている高さ
function coveredHeight(viewport) {
  if (narrow.matches || !document.activeElement?.closest(".chatcol")) return 0;
  const { clientWidth, clientHeight } = document.documentElement;
  // 指で拡大している間も見える範囲は狭くなる。Safari の表示倍率は scale に出るが、幅は狭くならない
  if (viewport.width < clientWidth * 0.95) return 0;
  return clientHeight - viewport.height;
}

function fit(viewport) {
  const covered = coveredHeight(viewport);
  const open = covered > KEYBOARD_MIN_PX;
  const log = document.querySelector(".log");
  const atBottom = log && log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
  document.body.classList.toggle("kb", open);
  if (open) {
    document.documentElement.style.setProperty("--kb-cover", `${covered}px`);
    window.scrollTo(0, 0);
  }
  if (atBottom) log.scrollTop = log.scrollHeight;
}

// Safari は入力欄が隠れそうだと画面をずらし、戻すとまたずらして揺れ続ける。
// 選んだ瞬間だけ上にあるように見せて、ずらされないようにする
function hideFromSafari(input) {
  input.style.transform = "translateY(-200vh)";
  setTimeout(() => { input.style.transform = ""; }, 50);
}

export function followKeyboard() {
  const viewport = window.visualViewport;
  if (!viewport) return;
  let timer = 0;
  // キーボードが出る間は高さが何度も変わるので、落ち着いてから合わせる
  const settle = () => {
    clearTimeout(timer);
    timer = setTimeout(() => fit(viewport), 120);
  };
  viewport.addEventListener("resize", settle);
  document.addEventListener("focusout", settle);
  document.addEventListener("focusin", (e) => {
    if (narrow.matches || !matchMedia("(pointer: coarse)").matches || !e.target.matches?.(".chatcol textarea")) return;
    hideFromSafari(e.target);
    settle();
  });
  holdPage();
}
