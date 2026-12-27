import { el } from "./dom.js";

// 戻り方を聞く。戻り値は "chat"、"files"、やめた場合は null
export function askRewind() {
  return new Promise((done) => {
    const button = (label, value, extra = "") => {
      const node = el("button", { type: "button", className: `k-btn${extra}`, textContent: label });
      node.addEventListener("click", () => close(value));
      return node;
    };
    const dlg = el("dialog", { className: "newwork rewinddlg" }, [
      el("h3", { textContent: "このメッセージの前まで戻しますか" }),
      el("p", { textContent: "ここから後のやりとりは claude の記憶から消え、このメッセージは入力欄に戻ります。" }),
      el("p", { textContent: "ファイルも戻すと、後から手で直した分も上書きされます。コマンドで変えた分は戻りません。" }),
      el("div", { className: "dlgbtns" }, [button("やめる", null), button("会話とファイルを戻す", "files"), button("会話だけ戻す", "chat", " primary")]),
    ]);
    function close(value) {
      dlg.close();
      dlg.remove();
      done(value);
    }
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(null); });
    document.body.append(dlg);
    dlg.showModal();
  });
}
