import { api } from "../api.js";

export const STAGES = [
  [["ci-report.jsonc"], "CI 確認", "s-ci"],
  [["qa-report.jsonc"], "受け入れ確認", "s-ci"],
  [["review.jsonc"], "レビュー", "s-check"],
  [["test-report.jsonc"], "テスト", "s-check"],
  [["plan.jsonc"], "計画", "s-early"],
  [["feature.jsonc"], "下書き", "s-draft"],
];
export const HIDDEN_STAGES = ["下書き"];
export const CLOSED_STAGES = ["完了", "中断"];
export const GROUPS = [
  ["進行中", ["進行中"]],
  ["待ち", ["待ち"]],
  ["完了", CLOSED_STAGES],
];
export const COLUMNS = ["進行中", "待ち", "完了"];
const columnOf = (stage) => (CLOSED_STAGES.includes(stage) ? stage : stage === "待ち" ? "待ち" : "進行中");

export const state = {
  features: [],
  board: {},
  usage: null,
  working: new Set(),
  alive: new Set(),
  bg: new Map(),
  ctx: new Map(),
  query: "",
  shown: { 待ち: false, 完了: false },
  queueCounts: {},
  watching: {},
  permissions: new Map(),
};

export function parseJsonc(text) {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    if (c === '"') {
      let j = i + 1;
      while (j < text.length && text[j] !== '"') j += text[j] === "\\" ? 2 : 1;
      out += text.slice(i, j + 1);
      i = j + 1;
    } else if (text.startsWith("//", i)) {
      while (i < text.length && text[i] !== "\n") i++;
    } else if (text.startsWith("/*", i)) {
      const end = text.indexOf("*/", i + 2);
      i = end < 0 ? text.length : end + 2;
    } else {
      out += c;
      i++;
    }
  }
  return JSON.parse(out);
}

function readText(row, name) {
  const text = row.texts && row.texts[name];
  if (!text) return {};
  try { return parseJsonc(text) || {}; } catch { return {}; }
}

function stateStage(contract, work) {
  const byContract = { running: ["実行中", "s-run"], blocked: ["待ち", "s-wait"], done: ["完了", "s-done"] }[contract.status];
  if (byContract) return byContract;
  return { in_progress: ["実行中", "s-run"], done: ["完了", "s-done"], blocked: ["待ち", "s-wait"], suspended: ["中断", "s-done"] }[work.status] || null;
}

function featureOf(row) {
  const files = row.files || [];
  const stage = STAGES.find(([names]) => names.some((n) => files.includes(n)));
  const work = readText(row, "work.jsonc");
  const contract = readText(row, "run-contract.jsonc");
  const memo = readText(row, "feature.jsonc");
  const repo = String(memo.repo || work.repo || contract.repo || "");
  const title = String(memo.title || work.title || "");
  const [stageLabel, stageClass] = stateStage(contract, work) || (stage ? [stage[1], stage[2]] : [files.length ? "その他" : "空", ""]);
  return { name: row.name, files, repo, title, stage: stageLabel, stageClass, updated: row.updated || 0 };
}

function applyStatus(rows) {
  const working = new Set();
  const alive = new Set();
  const bg = new Map();
  const ctx = new Map();
  const permissions = new Map();
  for (const row of rows) {
    if (row.permissions && row.permissions.length) permissions.set(row.name, row.permissions);
    if (row.working) working.add(row.name);
    if (row.alive) alive.add(row.name);
    if (row.bg) bg.set(row.name, row.bg);
    if (row.ctx && row.ctx.window) ctx.set(row.name, { ratio: row.ctx.tokens / row.ctx.window, tokens: row.ctx.tokens, window: row.ctx.window });
  }
  Object.assign(state, { working, alive, bg, ctx, permissions });
}

export async function loadAll() {
  const data = await api.overview(false);
  state.features = data.items.map(featureOf).sort((a, b) => b.name.localeCompare(a.name));
  state.board = data.board && typeof data.board === "object" ? data.board : {};
  state.usage = data.usage && Object.keys(data.usage).length ? data.usage : null;
  applyStatus(data.items);
  state.queueCounts = data.counts || {};
  state.watching = data.watching || {};
}

export async function loadStatus() {
  const data = await api.overview(true);
  state.usage = data.usage && Object.keys(data.usage).length ? data.usage : null;
  state.board = data.board && typeof data.board === "object" ? data.board : state.board;
  applyStatus(data.items);
}

export const effectiveColumn = (f) => (COLUMNS.includes(state.board[f.name]) ? state.board[f.name] : columnOf(f.stage));

export async function moveCard(name, column) {
  const f = state.features.find((x) => x.name === name);
  if (!f || effectiveColumn(f) === column) return false;
  const next = { ...state.board };
  if (columnOf(f.stage) === column) delete next[name];
  else next[name] = column;
  try {
    await api.setBoard(next);
    state.board = next;
    return true;
  } catch (e) {
    alert(`ボードを保存できませんでした: ${e.message}`);
    return false;
  }
}
