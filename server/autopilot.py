"""自動走行。進行役の claude が、人の代わりに作業する claude へ指示を出す。

試しの機能なので、このファイルと web/ui/app/autopilot.js と autopilot.css、tests/test_autopilot.py を消し、
ほかのファイルで autopilot を呼んでいる箇所を消せば外れる。
"""
import json
import os
import subprocess
import threading
import uuid

import rewind
from claude_session import read_model
from comment_store import append_comment, pending_comments, read_comments, thread_of, write_json_atomic
from runtime import CFG, CHAT_THREAD, HUB, log

STATE_FILE = ".autopilot.json"
MAX_LIMIT = 100
MAX_HISTORY = 300_000
TIMEOUT = 15 * 60
FAILED = ("画面なしの Claude が失敗しました", "中断しました。")

SCHEMA = json.dumps({
    "type": "object",
    "properties": {"action": {"type": "string", "enum": ["send", "done", "ask"]}, "text": {"type": "string"}},
    "required": ["action", "text"],
})

ROLE = (
    "あなたは進行役です。人の代わりに、作業する Claude へ指示を出して、目的まで進めます。"
    "あなたはファイルを読むことだけできます。書き換えやコマンドの実行が必要なときは、作業する Claude に指示してください。"
    "作業する Claude の報告は、必要ならファイルを読んで確かめてください。"
    "返答の action は次の 3 つです。"
    "send は、text が作業する Claude にそのまま届きます。"
    "done は、達成の条件を満たしたと確かめられたときです。text に理由を書きます。"
    "ask は、人の判断や操作が必要で先に進めないときです。text に何をしてほしいかを書きます。"
)

LOCK = threading.RLock()
thinking = {}
requests = None


def configure(queue):
    global requests
    requests = queue


def load(folder):
    try:
        with open(os.path.join(folder, STATE_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(folder, state):
    write_json_atomic(os.path.join(folder, STATE_FILE), state)
    HUB.publish(kind="autopilot", name=os.path.basename(folder))


def view(folder):
    state = load(folder)
    return {
        "on": bool(state.get("on")),
        "thinking": folder in thinking,
        **{k: state.get(k, d) for k, d in (("goal", ""), ("done_when", ""), ("limit", 10), ("count", 0))},
    }


def chat_of(folder):
    return [c for c in read_comments(folder) if thread_of(c) == CHAT_THREAD and not c.get("rewound")]


def note(folder, text):
    append_comment(folder, {"file": CHAT_THREAD[0], "quote": CHAT_THREAD[1], "text": text, "status": "done", "by": "autopilot"})


def start(folder, goal, done_when, limit):
    with LOCK:
        stop(folder)
        save(folder, {"on": True, "run": str(uuid.uuid4()), "goal": goal, "done_when": done_when, "limit": limit, "count": 0})


def stop(folder, reason=None):
    with LOCK:
        state = load(folder)
        if not state.get("on"):
            return
        proc = thinking.get(folder)
        if proc:
            proc.kill()
        save(folder, {**state, "on": False})
        note(folder, f"自動走行を止めました。{reason or '停止ボタンが押されました。'}")


def waiting_request(folder):
    """作業する claude が積んだコマンドの依頼が、人の返事か実行の終わりを待っているか"""
    if requests is None:
        return False
    pattern = f"*-{os.path.basename(folder)}.sh"
    if any(requests.pending.glob(pattern)):
        return True
    return any(requests._get_status(p.name).get("state") == "running" for p in requests.done.glob(pattern))


def tick(manager, work):
    folder = work.folder
    if folder in thinking or not load(folder).get("on"):
        return
    if work.running() or work.background() or work.permissions or pending_comments(folder) or waiting_request(folder):
        return
    with LOCK:
        state = load(folder)
        if not state.get("on") or folder in thinking:
            return
        chat = chat_of(folder)
        seen = state.get("seen")
        if seen and not any(c.get("created") == seen for c in chat):
            # 会話が戻されたので、進行役は覚え直す
            seen, state["sid"] = None, None
        new = [c for c in chat if not (c.get("by") and c.get("status") == "done") and (not seen or c.get("created", "") > seen)]
        replies = [c for c in new if c.get("status") == "done"]
        if seen and not replies:
            return
        if seen and replies[-1].get("text", "").startswith(FAILED):
            return stop(folder, "作業する Claude が失敗したか、中断されました。")
        if state["count"] >= state["limit"]:
            return stop(folder, f"回数の上限 {state['limit']} 回に達しました。")
        thinking[folder] = None
    threading.Thread(target=think, args=(manager, work, state, seen, new, chat), daemon=True).start()


def prompt_of(folder, state, seen, new):
    who = lambda c: "あなた" if c.get("by") else "人" if c.get("status") != "done" else "作業する Claude"
    history = "\n\n".join(f"[{who(c)}]\n{c.get('text', '')}" for c in new if c.get("status") != "cancelled")[-MAX_HISTORY:]
    parts = [
        f"目的:\n{state['goal']}",
        f"達成の条件:\n{state['done_when'] or '目的が果たせたこと'}",
        f"あなたが指示を送れる残りの回数: {state['limit'] - state['count']}",
        f"作業フォルダ: {folder}\n手順書は timeline.jsonc、成果物はこのフォルダの中にあります。",
        f"{'新しいやりとり' if seen else 'これまでの会話'}:\n{history or 'まだありません。最初の指示を出してください。'}",
    ]
    return "\n\n".join(parts)


def ask_director(folder, state, prompt):
    sid = state.get("sid")
    new_sid = sid or str(uuid.uuid4())
    model, effort = read_model(folder)
    args = list(CFG.claude_cmd) + [
        "-p", "--output-format", "json",
        "--restricted", "--strict-mcp-config", "--disable-slash-commands",
        "--tools", "Read,Grep,Glob", "--allowedTools", "Read Grep Glob",
        "--add-dir", CFG.work_root,
        "--json-schema", SCHEMA, "--append-system-prompt", ROLE,
        "--resume" if sid else "--session-id", new_sid,
    ] + (["--model", model] if model else []) + (["--effort", effort] if effort else [])
    with open(os.path.join(folder, ".autopilot.log"), "ab") as errlog:
        proc = subprocess.Popen(args, cwd=CFG.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errlog, text=True)
    with LOCK:
        # 起動する間に止められたら、動かさない
        if load(folder).get("run") != state["run"] or not load(folder).get("on"):
            proc.kill()
        thinking[folder] = proc
    HUB.publish(kind="autopilot", name=os.path.basename(folder))
    try:
        out, _ = proc.communicate(prompt, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError("時間内に終わりませんでした")
    result = json.loads(out or "{}")
    answer = result.get("structured_output")
    if proc.returncode or result.get("is_error") or not isinstance(answer, dict):
        raise RuntimeError(str(result.get("result") or f"終了コード {proc.returncode}")[:300])
    return new_sid, answer


def think(manager, work, state, seen, new, chat):
    folder = work.folder
    try:
        sid, answer = ask_director(folder, state, prompt_of(folder, state, seen, new))
        with LOCK:
            latest = load(folder)
            if not latest.get("on") or latest.get("run") != state["run"]:
                return
            latest["sid"] = sid
            # 考えている間に会話が進んだら、その返事は古いので送らない
            if work.running() or [c.get("created") for c in chat_of(folder)] != [c.get("created") for c in chat]:
                return save(folder, latest)
            text = str(answer.get("text", "")).strip()
            if answer.get("action") != "send" or not text:
                save(folder, latest)
                lead = "達成したと判断しました。" if answer.get("action") == "done" else "判断が必要です。"
                return stop(folder, f"{lead}\n\n{text}")
            entry = append_comment(folder, {"file": CHAT_THREAD[0], "quote": CHAT_THREAD[1], "text": text, "status": "open", "by": "autopilot"})
            save(folder, {**latest, "count": latest["count"] + 1, "seen": entry["created"]})
        threading.Thread(target=manager.kick, args=(work.name,), daemon=True).start()
    except Exception as e:
        log(work.name, "自動走行の失敗", e)
        if load(folder).get("run") == state["run"]:
            stop(folder, f"進行役の Claude が失敗しました: {e}")
    finally:
        thinking.pop(folder, None)
        HUB.publish(kind="autopilot", name=os.path.basename(folder))


def handle(request, path, body=None):
    """受け口。自分の宛先でなければ False。body があれば POST"""
    parts = path.split("/")
    if len(parts) != 5 or parts[1:3] != ["api", "works"] or parts[4] != "autopilot":
        return False
    if request.scope != "app":
        request.audit("reject", why="scope", path=path)
        request.send_json(403, {"error": "ui only"})
        return True
    folder = request.folder_of(parts[3])
    if not folder:
        return True
    if body is None:
        request.send_json(200, view(folder))
        return True
    if body.get("action") == "stop":
        stop(folder)
    elif body.get("action") == "start":
        goal, done_when, limit = body.get("goal"), body.get("done_when", ""), body.get("limit")
        if not (isinstance(goal, str) and goal.strip() and isinstance(done_when, str) and type(limit) is int and 1 <= limit <= MAX_LIMIT):
            request.send_json(400, {"error": f"目的と、1 から {MAX_LIMIT} の回数が必要です"})
            return True
        start(folder, goal.strip(), done_when.strip(), limit)
        threading.Thread(target=request.manager.kick, args=(parts[3],), daemon=True).start()
    else:
        request.send_json(400, {"error": "bad action"})
        return True
    request.audit("autopilot", work=parts[3], action=body.get("action"))
    request.send_json(200, view(folder))
    return True
