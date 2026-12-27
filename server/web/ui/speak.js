import { el } from "./dom.js";

const SPEAKER_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11"/></svg>';
const STOP_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1.5"/></svg>';
// 長い文を 1 つで渡すと、途中で黙るブラウザがある
const CHUNK = 160;

// 声に出して意味がないもの、記号として読まれるものを落とす
export function speechText(markdown) {
  return markdown
    .replace(/\r\n/g, "\n")
    .replace(/^```[\s\S]*?(^```[ \t]*$|(?![\s\S]))/gm, "コードは省略します。")
    .replace(/(^\|.*(\n|$))+/gm, "表は省略します。\n")
    .replace(/\[画像: [^\]]*\]/g, "")
    .replace(/\[([^\]\n]+)\]\([^)\s]+\)/g, "$1")
    .replace(/https?:\/\/[A-Za-z0-9\-._~:\/?#\[\]@!$&'()*+,;=%]+/g, "リンク")
    .replace(/^\s*(#{1,6}|>|[-*]|-{3,})\s*/gm, "")
    .replace(/\*\*|`/g, "")
    .replace(/\n{2,}/g, "\n")
    .trim();
}

export function chunks(text) {
  const out = [];
  for (const sentence of text.match(/[^。！？\n]+[。！？]?/g) || []) {
    for (let i = 0; i < sentence.length; i += CHUNK) {
      const piece = sentence.slice(i, i + CHUNK).trim();
      if (!piece) continue;
      if (out.length && out[out.length - 1].length + piece.length <= CHUNK) out[out.length - 1] += piece;
      else out.push(piece);
    }
  }
  return out;
}

// iPhone は消音モードだと、ページの音を鳴らさないことがある
const audioSession = (type) => { if (navigator.audioSession) navigator.audioSession.type = type; };

let playing = null;
// 参照を手放すと、読み終わりの知らせが来ないことがある
let queued = [];

function draw(button) {
  const on = button.dataset.key === playing;
  button.innerHTML = on ? STOP_ICON : SPEAKER_ICON;
  button.title = on ? "読み上げを止める" : "読み上げる";
  button.ariaLabel = button.title;
}

const drawAll = () => document.querySelectorAll(".msgspeak").forEach(draw);

export function stopSpeaking() {
  if (!playing) return;
  playing = null;
  queued = [];
  window.speechSynthesis.cancel();
  audioSession("auto");
  drawAll();
}

// 失敗の理由が画面に出ないと、端末の側の原因を調べられない
function fail(reason) {
  stopSpeaking();
  alert(`読み上げできませんでした: ${reason}`);
}

function speak(key, text) {
  stopSpeaking();
  // 声は指定しない。端末の声の一覧には、鳴らないものが混ざることがある
  queued = chunks(speechText(text)).map((piece) => Object.assign(new SpeechSynthesisUtterance(piece), { lang: "ja-JP" }));
  const [first, last] = [queued[0], queued[queued.length - 1]];
  if (!first) return;
  playing = key;
  const mine = queued;
  let started = false;
  first.onstart = () => { started = true; };
  last.onend = () => {
    if (queued !== mine) return;
    playing = null;
    queued = [];
    audioSession("auto");
    drawAll();
  };
  audioSession("playback");
  queued.forEach((u) => {
    // 自分で止めたときにも知らせが来るので、読んでいる最中のものだけを扱う
    u.onerror = (e) => { if (queued === mine) fail(e.error || "原因は分かりません"); };
    window.speechSynthesis.speak(u);
  });
  setTimeout(() => {
    if (queued !== mine || started || window.speechSynthesis.speaking) return;
    fail(`始まりません。日本語の声は ${window.speechSynthesis.getVoices().filter((v) => v.lang.startsWith("ja")).length} 個見えています`);
  }, 4000);
  drawAll();
}

// 読み上げの使えないブラウザでは null
export function speakButton(m) {
  if (!window.speechSynthesis) return null;
  const button = el("button", { className: "msgcopy msgspeak", type: "button" });
  button.dataset.key = m.created;
  draw(button);
  button.addEventListener("click", () => (playing === m.created ? stopSpeaking() : speak(m.created, m.text)));
  return button;
}
