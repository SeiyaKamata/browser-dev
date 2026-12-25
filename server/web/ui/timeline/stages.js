// PR のカードに出す状態と段階。server/prstages.py と同じ判定にする
export const actionableOf = (p) => (p.actionable ?? p.unresolved);
export const prState = (p) => {
  if (p.ci.pending > 0 || p.ci.state === "PENDING") return ["CI 実行中", "accent"];
  if (p.ci.failed.length || p.ci.state === "FAILURE" || p.ci.state === "ERROR" || p.mergeable === "CONFLICTING") return ["要修正", "danger"];
  if (actionableOf(p) > 0 || p.decision === "CHANGES_REQUESTED") return ["指摘対応", "danger"];
  if (p.unresolved > 0) return ["再レビュー待ち", ""];
  if (p.draft) return ["draft", ""];
  if (p.decision === "APPROVED") return ["approve 済み", "ok"];
  return ["レビュー待ち", ""];
};
const STAGES = ["実装", "ローカル AI レビュー", "PR 作成", "CI", "AI レビュー", "指摘対応", "自分のレビュー", "Ready", "承認", "マージ済み"];
const LOCAL = ["impl", "rabbit", "", "", "", "", "self", "", "", ""];
const STAGE_IDS = ["impl", "rabbit", "create", "ci", "ai", "fix", "self", "ready", "approval", "merged"];
export const NEXT = { todo: "doing", doing: "done", done: "skip", skip: "todo" };
export function prStages(p, local = {}) {
  const mark = (key, auto) => {
    const v = local[key] || "todo";
    if (v === "skip") return "skip";
    if (v === "done" || auto) return "done";
    return v === "doing" ? "run" : "todo";
  };
  const ci = p ? p.ci || {} : {};
  const ciFail = ci.failed?.length || ci.state === "FAILURE" || ci.state === "ERROR" || Boolean(p && p.mergeable === "CONFLICTING");
  const ciRun = ci.pending > 0 || ci.state === "PENDING";
  let ai = "todo";
  if (p) ai = p.ai?.reviewed ? "done" : p.ai?.sent ? "run" : "todo";
  let fix = "todo";
  if (p) fix = p.merged ? "done" : ai === "todo" || ai === "run" ? "todo" : p.draft && actionableOf(p) > 0 ? "fail" : "done";
  let approval = "todo";
  if (p && p.merged) approval = "done";
  else if (p && !p.draft) approval = p.decision === "APPROVED" ? "done" : p.decision === "CHANGES_REQUESTED" || actionableOf(p) > 0 ? "fail" : "wait";
  const states = [
    mark("impl", Boolean(p)),
    mark("rabbit", Boolean(p && p.merged)),
    p ? "done" : "todo",
    !p ? "todo" : ciFail ? "fail" : ciRun ? "run" : ci.state === "SUCCESS" ? "done" : "todo",
    ai,
    fix,
    mark("self", Boolean(p && p.self_reviewed)),
    !p ? "todo" : p.draft ? "todo" : "done",
    approval,
    p && p.merged ? "done" : "todo",
  ];
  const from = p ? 2 : 0;
  const first = states.findIndex((x, i) => i >= from && (x === "todo" || x === "run"));
  return STAGES.map((name, i) => ({ name, id: STAGE_IDS[i], key: LOCAL[i] || "", state: states[i] === "todo" && i === first ? "now" : states[i] }));
}
