"""会話を過去のメッセージの前まで戻す。戻り先の控えと、claude の呼び出し。"""
import glob
import json
import os
import subprocess
import time
import uuid

from comment_store import folder_lock, load_comments, pending_comments, thread_of, write_comments, write_json_atomic
from runtime import BIN_DIR, CFG, CHAT_THREAD, HUB, log

STATE_FILE = ".rewind.json"
# これを付けて起動した回の分だけ、claude はファイルの控えを残す
CHECKPOINT_ENV = {"CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING": "true"}


class RewindError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def load(folder):
    try:
        with open(os.path.join(folder, STATE_FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def update(folder, **changes):
    write_json_atomic(os.path.join(folder, STATE_FILE), {**load(folder), **changes})


def current_sid(folder):
    try:
        with open(os.path.join(folder, ".session"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def record(folder, created, sid, turn_uuid, first):
    """送るメッセージに戻り先を残す。直前の返事が分からないときは残さない。"""
    state = load(folder)
    prev = "" if first else (state.get("last") if state.get("sid") == sid else None)
    if prev is None:
        return
    with folder_lock(folder):
        comments = load_comments(folder)
        for c in comments:
            if c.get("created") == created:
                c["rewind"] = {"uuid": turn_uuid, "prev": prev, "sid": sid, "at": time.time()}
                write_comments(folder, comments)
                break


def compacted(folder):
    # 要約より前の返事は指定できないので、直前の返事も忘れる
    update(folder, compacted=time.time(), last=None)
    HUB.publish(kind="comments", name=os.path.basename(folder))


def usable(comment, sid, since):
    info = comment.get("rewind")
    return (bool(info) and thread_of(comment) == CHAT_THREAD and not comment.get("rewound")
            and info.get("sid") == sid and info.get("at", 0) > since)


def for_screen(folder, comments):
    """画面には ID を渡さず、戻れるかどうかだけを付ける。"""
    sid, since = current_sid(folder), load(folder).get("compacted", 0)
    shown = []
    for c in comments:
        item = {k: v for k, v in c.items() if k != "rewind"}
        if usable(c, sid, since):
            item["rewindable"] = True
        shown.append(item)
    return shown


def in_transcript(sid, message_uuid):
    """claude の記録の、最後の要約より後にあるか。"""
    for path in glob.glob(os.path.join(CFG.projects, "*", sid + ".jsonl")):
        found = False
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("subtype") == "compact_boundary" and not row.get("isSidechain"):
                    found = False
                elif row.get("uuid") == message_uuid:
                    found = True
        if found:
            return True
    return False


def restore_files(sid, message_uuid):
    env = dict(os.environ, **CHECKPOINT_ENV)
    env["PATH"] = os.pathsep.join([str(BIN_DIR), env.get("PATH", "")])
    try:
        done = subprocess.run(list(CFG.claude_cmd) + ["-p", "--resume", sid, "--rewind-files", message_uuid],
                              cwd=CFG.cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RewindError(500, f"ファイルを戻せませんでした: {e}")
    if done.returncode:
        detail = (done.stderr or done.stdout).strip()[:200]
        raise RewindError(409, f"ファイルを戻せませんでした。会話も変えていません: {detail}")


def rewind(work, created, files):
    """work は止まっている必要がある。呼ぶ側が、ほかの処理が始まらないようにする。"""
    folder = work.folder
    sid = current_sid(folder)
    comments = load_comments(folder)
    index = next((i for i, c in enumerate(comments) if c.get("created") == created), None)
    if index is None or not usable(comments[index], sid, load(folder).get("compacted", 0)):
        raise RewindError(409, "このメッセージには戻れません")
    if pending_comments(folder):
        raise RewindError(409, "待っているメッセージがあります。取り消すか、返事を待ってください")
    target = comments[index]
    info = target["rewind"]
    if info["prev"] and not in_transcript(sid, info["prev"]):
        raise RewindError(409, "claude の記録に戻り先が見つかりません")
    work.stop()
    if files:
        restore_files(sid, info["uuid"])
    if info["prev"]:
        update(folder, sid=sid, last=info["prev"], resume_at=info["prev"])
    else:
        # 最初のメッセージより前はないので、新しい会話にする
        with open(os.path.join(folder, ".session"), "w", encoding="utf-8") as f:
            f.write(str(uuid.uuid4()) + "\n")
        update(folder, sid="", last=None, resume_at=None, compacted=0)
    with folder_lock(folder):
        comments = load_comments(folder)
        for c in comments[index:]:
            if thread_of(c) == CHAT_THREAD:
                c["rewound"] = True
        write_comments(folder, comments)
    log(work.name, "会話を戻した", created, "ファイルも" if files else "")
    HUB.publish(kind="comments", name=os.path.basename(folder))
    return target.get("text", "")
