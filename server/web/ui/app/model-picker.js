import { api } from "../api.js";
import { el } from "../dom.js";

const MODELS = [["", "既定"], ["sonnet", "sonnet"], ["opus", "opus"], ["haiku", "haiku"], ["fable", "fable"]];
const EFFORTS = [["", "既定"], ["low", "low"], ["medium", "medium"], ["high", "high"], ["xhigh", "xhigh"], ["max", "max"]];

// 入力欄の下に出す選択と、スマホのメニューに出す同じ選択を作る
export async function createModelPicker(name) {
  const modelSel = el("select", {}, MODELS.map(([v, t]) => el("option", { value: v, textContent: t })));
  const effortSel = el("select", {}, EFFORTS.map(([v, t]) => el("option", { value: v, textContent: t })));
  const optNote = el("span", { className: "note" });
  try {
    const saved = await api.model(name);
    modelSel.value = saved.model || "";
    effortSel.value = saved.effort || "";
  } catch {}
  const saveModel = async () => {
    try {
      await api.setModel(name, { model: modelSel.value, effort: effortSel.value });
      optNote.textContent = "選びました。動いていない間に、起動し直されます";
      setTimeout(() => { optNote.textContent = ""; }, 4000);
    } catch (e) {
      alert(`モデルの設定を保存できませんでした: ${e.message}`);
    }
  };
  modelSel.addEventListener("change", saveModel);
  effortSel.addEventListener("change", saveModel);
  const mirror = (source, options) => {
    const sel = el("select", {}, options.map(([v, t]) => el("option", { value: v, textContent: t })));
    sel.value = source.value;
    sel.addEventListener("change", () => {
      source.value = sel.value;
      saveModel();
    });
    return sel;
  };
  const sheetModel = mirror(modelSel, MODELS);
  const sheetEffort = mirror(effortSel, EFFORTS);
  return {
    nodes: [el("span", { textContent: "model" }), modelSel, el("span", { textContent: "effort" }), effortSel, optNote],
    rows: [
      el("label", { className: "mrow" }, [el("span", { textContent: "model" }), sheetModel]),
      el("label", { className: "mrow" }, [el("span", { textContent: "effort" }), sheetEffort]),
    ],
  };
}
