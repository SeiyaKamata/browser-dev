import contextlib
import fcntl
import glob
import json
import os
import queue
import re
import subprocess
import threading
import time
import uuid
import datetime
from pathlib import Path


class Config:
    work_root = ""
    cwd = ""
    claude_cmd = ["claude"]
    projects = os.path.expanduser("~/.claude/projects")
    poll = 5.0
    watch = 1.0
    idle_stop = 30 * 60
    turn_timeout = 30 * 60
    turn_limit = 3 * 60 * 60
    bg_stale = 3 * 60 * 60
    selection_since = "2026-11-25T04:35:04.000Z"


CFG = Config()
SETTINGS = "headless.json"
MODEL_FILE = ".model.json"
MODELS = {"sonnet", "opus", "haiku", "fable"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
PLUGIN_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = PLUGIN_DIR / "bin"
CHAT_THREAD = ("index.html", "会話")
SYSTEM_NOTE = (
    "このセッションは画面なしで動いています。"
    "返答は、受付のプログラムが、会話の欄へそのまま書きます。"
    "comments_cli.py reply で会話欄に自分で書くと、返信が二重になります。この会話の過去の指示や、スキルの手順に comments_cli.py reply や cm.py reply とあっても、使わないでください。"
    "最後の発言だけが、返信になります。"
    "会話の本文に [画像: 絶対パス] の行があるときは、その画像を Read ツールで読んでから答えてください。"
)
SECRETS = re.compile(
    r"(sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)
REPLY_LOCK = threading.Lock()


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


class Hub:
    """画面へ押し出す通知。番号つきで少しだけ覚え、SSE の再接続で取りこぼさないようにする。"""

    def __init__(self):
        self.cond = threading.Condition()
        self.seq = 0
        self.items = []

    def publish(self, **event):
        with self.cond:
            self.seq += 1
            self.items.append((self.seq, event))
            del self.items[:-200]
            self.cond.notify_all()

    def wait(self, after, timeout):
        with self.cond:
            if not any(n > after for n, _ in self.items):
                self.cond.wait(timeout)
            return [(n, e) for n, e in self.items if n > after]


HUB = Hub()


def now(offset_ms=0):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(milliseconds=offset_ms)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


@contextlib.contextmanager
def folder_lock(folder):
    with open(os.path.join(folder, ".cm.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def load_comments(folder):
    try:
        with open(os.path.join(folder, "comments.jsonc"), encoding="utf-8") as f:
            body = f.read()
    except FileNotFoundError:
        return []
    if not body.strip():
        return []
    data = json.loads(body)
    comments = data.get("comments") if isinstance(data, dict) else None
    if not isinstance(comments, list):
        raise ValueError("comments の配列がありません")
    return comments


def read_comments(folder):
    try:
        return load_comments(folder)
    except (OSError, ValueError):
        return []


def write_comments(folder, comments):
    path = os.path.join(folder, "comments.jsonc")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"comments": comments}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def append_comment(folder, entry):
    with folder_lock(folder):
        try:
            comments = load_comments(folder)
        except ValueError as e:
            # 空とみなして書くと全件が消えるので、読めない中身はよけてから書く
            path = os.path.join(folder, "comments.jsonc")
            kept = f"{path}.broken-{time.time_ns()}"
            os.replace(path, kept)
            log("comments.jsonc が読めないので退避しました", kept, e)
            comments = []
        used = {c.get("created") for c in comments}
        offset = 0
        while now(offset) in used:
            offset += 1
        entry = {**entry, "created": now(offset)}
        comments.append(entry)
        write_comments(folder, comments)
    HUB.publish(kind="comments", name=os.path.basename(folder))
    return entry


def write_json_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_model(folder):
    try:
        with open(os.path.join(folder, MODEL_FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return ("", "")
    return (data.get("model") if data.get("model") in MODELS else "", data.get("effort") if data.get("effort") in EFFORTS else "")


def thread_of(c):
    return (c.get("file"), c.get("quote"))


def eligible(c):
    return thread_of(c) == CHAT_THREAD or str(c.get("created", "")) >= CFG.selection_since


def pending_comments(folder):
    return [c for c in read_comments(folder) if c.get("status") == "open" and c.get("text") and eligible(c)]


def set_status(folder, createds, status):
    with folder_lock(folder):
        comments = read_comments(folder)
        changed = False
        for c in comments:
            if c.get("status") == "open" and c.get("created") in createds:
                c["status"] = status
                changed = True
        if changed:
            write_comments(folder, comments)
    if changed:
        HUB.publish(kind="comments", name=os.path.basename(folder))
    return changed


def cancel_queued(folder, created):
    return set_status(folder, {created}, "cancelled")


def reply(folder, text, thread=CHAT_THREAD, to=None):
    text = SECRETS.sub("[伏せ字]", text).strip() or "（返答が空でした）"
    entry = {"file": thread[0], "quote": thread[1], "text": text, "status": "done"}
    if to:
        entry["to"] = to
    with REPLY_LOCK:
        append_comment(folder, entry)


def turn_text(thread, texts):
    body = "\n\n".join(texts)
    if thread == CHAT_THREAD:
        return body
    return f"[{thread[0]} の「{str(thread[1])[:200]}」へのコメントです。返信は、この箇所への返信として貼られます]\n{body}"


def sid_running(sid):
    out = subprocess.run(["pgrep", "-f", "--", sid], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out if int(p) != os.getpid()]


def transcript_exists(sid):
    return bool(glob.glob(os.path.join(CFG.projects, "*", sid + ".jsonl")))


class TurnInterrupted(Exception):
    pass


class Work:
    def __init__(self, folder):
        self.folder = folder
        self.name = os.path.basename(folder)
        self.proc = None
        self.events = None
        self.busy = False
        self.last_active = time.time()
        self.thread = None
        self.current_thread = None
        self.task_threads = {}
        self.ctx_tokens = 0
        self.ctx = None
        self.interrupting = False
        self.queue_sig = None
        self.queue_cache = []
        self.running_thread = None
        self.processing = []
        self.working_since = 0
        self.progress = []
        self.stdin_lock = threading.Lock()
        self.sent = {}
        self.bg_count = 0
        self.bg_kinds = {}
        self.last_notified = None
        self.applied_model = None
        self.permissions = {}
        self.injectable = False
        self.injected = {}
        self.absorbed = set()
        self.auto = False

    def settings(self):
        try:
            with open(os.path.join(self.folder, SETTINGS), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def session_id(self):
        path = os.path.join(self.folder, ".session")
        try:
            with open(path, encoding="utf-8") as f:
                sid = f.read().strip()
            if sid:
                return sid
        except OSError:
            pass
        sid = str(uuid.uuid4())
        with open(path, "w", encoding="utf-8") as f:
            f.write(sid + "\n")
        return sid

    @property
    def bg_agents(self):
        return sum(1 for k in self.bg_kinds.values() if k == "local_agent")

    @property
    def bg_commands(self):
        return max(0, self.bg_count - self.bg_agents)

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def autonomous(self):
        return self.auto and time.time() - self.last_active < CFG.turn_timeout

    def running(self):
        return self.busy or self.autonomous()

    def background(self):
        return self.bg_count > 0 and time.time() - self.last_active < CFG.bg_stale

    def state(self):
        bg = self.background()
        return {
            "name": self.name,
            "alive": self.alive(),
            "working": self.running() or bg,
            "agents": self.bg_agents if bg else 0,
            "commands": self.bg_commands if bg else 0,
            "since": self.working_since if self.running() else 0,
            "progress": self.progress if self.running() else [],
            "ctx": self.ctx,
            "processing": list(self.processing),
            "queued": self.queued(),
            "inject_thread": list(self.running_thread) if self.can_inject() and self.running_thread else None,
            "permissions": self.permission_list(),
        }

    def can_inject(self):
        return self.busy and self.alive() and self.injectable and not self.interrupting and not self.permissions

    def permission_list(self):
        return [{"id": rid, **{k: v for k, v in item.items() if k != "input"}} for rid, item in sorted(self.permissions.items(), key=lambda kv: kv[1]["at"])]

    def add_permission(self, event):
        request = event.get("request") or {}
        tool_input = request.get("input") or {}
        rid = event.get("request_id")
        if not rid:
            return
        shown = {"file_path", "old_string", "new_string", "content", "command"}
        cut = False

        def clip(value, limit):
            nonlocal cut
            text = str(value or "")
            if len(text) > limit:
                cut = True
            return text[:limit]

        item = {
            "tool": request.get("tool_name") or request.get("display_name") or "",
            "path": clip(tool_input.get("file_path"), 1000),
            "old": clip(tool_input.get("old_string"), 4000),
            "new": clip(tool_input.get("new_string"), 4000),
            "content": clip(tool_input.get("content"), 4000),
            "command": clip(tool_input.get("command"), 4000),
            "other": [[str(k), clip(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False), 500)] for k, v in tool_input.items() if k not in shown],
        }
        item["truncated"] = cut
        item["at"] = time.time()
        item["input"] = tool_input
        self.permissions[rid] = item
        self.publish_state()

    def send_permission_response(self, rid, response):
        message = {"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": response}}
        with self.stdin_lock:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()

    def answer_permission(self, rid, allow):
        item = self.permissions.get(rid)
        if item is None or not self.alive():
            return False
        if allow and item["truncated"]:
            return False
        response = {"behavior": "allow", "updatedInput": item["input"]} if allow else {"behavior": "deny", "message": "画面で拒否されました"}
        self.send_permission_response(rid, response)
        self.permissions.pop(rid, None)
        verb = "許可しました" if allow else "拒否しました"
        reply(self.folder, f"{verb}　{item['tool']}　{item['path'] or item['command'][:100]}", CHAT_THREAD, to=self.processing[0] if self.processing else None)
        self.publish_state()
        return True

    def queued(self):
        sig = []
        for name in ("comments.jsonc",):
            try:
                st = os.stat(os.path.join(self.folder, name))
                sig.append((st.st_mtime_ns, st.st_size))
            except OSError:
                sig.append(None)
        if sig != self.queue_sig:
            self.queue_sig = sig
            self.queue_cache = [c.get("created") for c in pending_comments(self.folder)]
        return [x for x in self.queue_cache if x not in self.processing]

    def publish_state(self):
        HUB.publish(kind="state", name=self.name, state=self.state())

    def start(self):
        sid = self.session_id()
        others = sid_running(sid)
        if others and not self.alive():
            raise RuntimeError(f"同じセッション番号の別のプロセスが動いています: {others}")
        cfg = self.settings()
        args = list(CFG.claude_cmd) + [
            "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--replay-user-messages",
            "--resume" if transcript_exists(sid) else "--session-id", sid,
            "--append-system-prompt", SYSTEM_NOTE,
            "--plugin-dir", str(PLUGIN_DIR),
            "--permission-prompt-tool", "stdio",
            "--allowedTools", " ".join(filter(None, [cfg.get("allowed_tools", ""), "Bash(bdev-request *)"])),
        ] + list(cfg.get("args", []))
        self.applied_model = read_model(self.folder)
        if self.applied_model[0]:
            args += ["--model", self.applied_model[0]]
        if self.applied_model[1]:
            args += ["--effort", self.applied_model[1]]
        env = dict(os.environ)
        env.update(CLAUDE_WORK_DIR=self.folder, CLAUDE_WORK_ROOT=CFG.work_root, PATH=os.pathsep.join([str(BIN_DIR), env.get("PATH", "")]))
        errlog = open(os.path.join(self.folder, ".headless.log"), "ab")
        self.proc = subprocess.Popen(
            args, cwd=CFG.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errlog,
            text=True, bufsize=1, start_new_session=True,
        )
        self.events = queue.Queue()
        self.task_threads = {}
        self.bg_count = 0
        self.bg_kinds = {}
        self.last_notified = None
        threading.Thread(target=self.read_events, args=(self.proc, self.events), daemon=True).start()
        log(self.name, "claude を起動", self.proc.pid, sid)
        self.publish_state()

    def read_events(self, proc, events):
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            self.last_active = time.time()
            if event.get("type") == "control_request" and (event.get("request") or {}).get("subtype") == "can_use_tool":
                try:
                    self.add_permission(event)
                except Exception as e:
                    log(self.name, "許可の確認の記録に失敗", e)
                    self.send_permission_response(event.get("request_id"), {"behavior": "deny", "message": "確認を画面に出せませんでした"})
                events.put({"type": "permission_wait"})
                continue
            if event.get("type") == "control_cancel_request" and self.permissions.pop(event.get("request_id"), None) is not None:
                self.publish_state()
                continue
            try:
                self.track_usage(event)
            except Exception as e:
                log(self.name, "使用量の記録に失敗", e)
            try:
                if not self.handle_event(event):
                    continue
            except Exception as e:
                log(self.name, "イベント処理の失敗", e)
            events.put(event)
        if self.permissions or self.auto:
            self.permissions.clear()
            self.auto = False
            self.publish_state()
        events.put(None)

    def note_progress(self, blocks):
        if not self.running():
            return
        kept = list(self.progress)
        for entry in progress_entries(blocks):
            if not kept or kept[-1] != entry:
                kept.append(entry)
        kept = kept[-PROGRESS_KEEP:]
        if kept != self.progress:
            self.progress = kept
            self.publish_state()

    def track_usage(self, event):
        kind = event.get("type")
        root = CFG.work_root
        if kind == "system" and event.get("subtype") == "init" and event.get("skills"):
            write_json_atomic(os.path.join(root, ".skills.json"), {"skills": sorted(event["skills"]), "updated": time.time()})
        elif kind == "rate_limit_event":
            windows = (event.get("rate_limit_info") or {}).get("unifiedWindows") or {}
            data = {name: {"utilization": w.get("utilization"), "resetsAt": w.get("resetsAt")} for name, w in windows.items()}
            data["updated"] = time.time()
            write_json_atomic(os.path.join(root, ".usage.json"), data)
            HUB.publish(kind="usage", usage=data)
        elif kind == "assistant" and not event.get("parent_tool_use_id"):
            if not self.busy and not self.auto:
                self.auto = True
                self.working_since = time.time()
                self.progress = []
                self.publish_state()
            self.note_progress((event.get("message") or {}).get("content"))
            usage = (event.get("message") or {}).get("usage") or {}
            self.ctx_tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        elif kind == "result" and self.ctx_tokens:
            windows = [int(m.get("contextWindow") or 0) for m in (event.get("modelUsage") or {}).values()]
            window = max(windows, default=0) or 1000000
            self.ctx = {"tokens": self.ctx_tokens, "window": window, "updated": time.time()}
            write_json_atomic(os.path.join(self.folder, ".ctx.json"), self.ctx)

    def handle_event(self, event):
        kind = event.get("type")
        sub = event.get("subtype")
        if kind == "system" and sub == "task_started":
            self.bg_count += 1
            self.bg_kinds[event.get("task_id")] = event.get("task_type") or ""
            if event.get("task_id") and self.current_thread:
                self.task_threads[event["task_id"]] = self.current_thread
            self.publish_state()
        elif kind == "system" and sub == "task_notification":
            self.bg_count = max(0, self.bg_count - 1)
            self.bg_kinds.pop(event.get("task_id"), None)
            self.last_notified = event.get("task_id")
            self.publish_state()
        elif kind == "result":
            uuids = event.get("user_message_uuids") or ([event["user_message_uuid"]] if event.get("user_message_uuid") else [])
            if uuids:
                if self.auto and not self.busy:
                    self.auto = False
                    self.progress = []
                    self.publish_state()
                return True
            if self.auto:
                self.auto = False
                self.progress = []
                self.publish_state()
            origin = event.get("origin") or {}
            body = (event.get("result") or "").strip()
            if body and not event.get("is_error"):
                tid = origin.get("senderTaskId") or self.last_notified
                thread = self.task_threads.get(tid) or CHAT_THREAD
                log(self.name, "裏処理の完了を返信", tid, thread)
                reply(self.folder, body, thread)
            return False
        return True

    def stop(self):
        if self.alive():
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
        self.proc = None
        self.auto = False
        self.publish_state()

    def turn(self, text, thread=CHAT_THREAD):
        while True:
            try:
                self.events.get_nowait()
            except queue.Empty:
                break
        mine = str(uuid.uuid4())
        self.sent[mine] = thread
        message = {"type": "user", "uuid": mine, "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
        with self.stdin_lock:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            self.injectable = True
        started = time.time()
        last_event = started
        accepted = False
        current_text = ""
        finals = []
        while True:
            left = min(last_event + CFG.turn_timeout, started + CFG.turn_limit) - time.time()
            if left <= 0:
                self.proc.kill()
                raise RuntimeError("返答が時間内に終わりませんでした")
            try:
                event = self.events.get(timeout=min(left, 5))
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise RuntimeError("claude が途中で終了しました")
                continue
            if event is None:
                raise RuntimeError("claude の出力が途切れました")
            last_event = time.time()
            kind = event.get("type")
            if kind == "user" and event.get("uuid") == mine:
                accepted = True
            elif kind == "assistant" and accepted and not event.get("parent_tool_use_id"):
                blocks = (event.get("message") or {}).get("content") or []
                piece = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
                if piece:
                    current_text = piece
            elif kind == "user" and accepted and event.get("isSynthetic") and "Stop hook feedback" in json.dumps(event.get("message"), ensure_ascii=False)[:200]:
                if current_text:
                    finals.append(current_text)
                current_text = ""
            elif kind == "result" and accepted:
                uuids = event.get("user_message_uuids") or [event.get("user_message_uuid")]
                if mine not in uuids:
                    continue
                with self.stdin_lock:
                    self.injectable = False
                    self.absorbed = set(uuids)
                if event.get("is_error"):
                    if self.interrupting:
                        raise TurnInterrupted()
                    raise RuntimeError(event.get("result") or event.get("subtype") or "エラー")
                threads = []
                for u in uuids:
                    t = self.sent.get(u)
                    if t and t not in threads:
                        threads.append(t)
                if current_text:
                    finals.append(current_text)
                answer = max(finals, key=len) if len(finals) > 1 else (event.get("result") or "")
                return answer, threads or [thread]

    def send_interrupt(self):
        self.interrupting = True
        message = {"type": "control_request", "request_id": str(uuid.uuid4()), "request": {"subtype": "interrupt"}}
        with self.stdin_lock:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()

    def request_interrupt(self, thread):
        if self.busy and self.alive() and thread == self.running_thread:
            self.send_interrupt()
            log(self.name, "中断を送った", thread)
            return "interrupting"
        return "none"

    def send_now(self, created):
        with self.stdin_lock:
            if not self.can_inject():
                return "unavailable"
            comment = next((c for c in pending_comments(self.folder) if c.get("created") == created), None)
            if comment is None or created in self.processing:
                return "none"
            if thread_of(comment) != self.running_thread:
                return "other_thread"
            uid = str(uuid.uuid4())
            message = {"type": "user", "uuid": uid, "message": {"role": "user", "content": [{"type": "text", "text": comment["text"]}]}}
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            self.sent[uid] = self.running_thread
            self.injected[uid] = created
            self.processing.append(created)
        log(self.name, "処理中のターンへコメントを送った", created)
        self.publish_state()
        return "sent"

    def cancel_comment(self, created):
        if self.busy and self.alive() and created in self.processing:
            self.send_interrupt()
            log(self.name, "処理中のコメントの中断を送った", created)
            return "interrupting"
        if cancel_queued(self.folder, created):
            self.publish_state()
            return "cancelled"
        return "none"

    def run(self):
        try:
            while True:
                items = pending_comments(self.folder)
                if not items:
                    break
                thread = thread_of(items[0])
                group = [items[0]]
                sent = {c.get("created") for c in group}
                try:
                    if not self.alive():
                        self.start()
                    self.current_thread = thread
                    self.running_thread = thread
                    self.processing = [c.get("created") for c in group]
                    self.injected = {}
                    self.absorbed = set()
                    self.working_since = time.time()
                    self.progress = []
                    self.publish_state()
                    answer, threads = self.turn(turn_text(thread, [c["text"] for c in group]), thread)
                    sent |= {created for uid, created in self.injected.items() if uid in self.absorbed}
                    set_status(self.folder, sent, "answered")
                    for t in threads:
                        reply(self.folder, answer, t, to=max(sent))
                except TurnInterrupted:
                    log(self.name, "中断された", thread)
                    set_status(self.folder, sent, "cancelled")
                    reply(self.folder, "中断しました。", thread, to=group[0].get("created"))
                except Exception as e:
                    log(self.name, "失敗", e)
                    self.stop()
                    set_status(self.folder, sent, "answered")
                    reply(self.folder, f"画面なしの Claude が失敗しました: {e}", thread, to=group[0].get("created"))
                self.injectable = False
                self.injected = {}
                self.interrupting = False
                self.running_thread = None
                self.processing = []
                self.progress = []
                self.last_active = time.time()
        except Exception as e:
            log(self.name, "作業スレッドの想定外の失敗", repr(e))
        finally:
            self.busy = False
            self.publish_state()


PROGRESS_ARGS = ("command", "file_path", "pattern", "path", "url", "query", "prompt", "skill")
PROGRESS_MAX = 1000
PROGRESS_KEEP = 40


def clip(text, limit=PROGRESS_MAX):
    text = str(text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def progress_entries(blocks):
    entries = []
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        kind = b.get("type")
        if kind == "tool_use":
            args = b.get("input") or {}
            arg = next((args[k] for k in PROGRESS_ARGS if isinstance(args.get(k), str) and args[k].strip()), "")
            title = args.get("description")
            entries.append({"kind": "tool", "text": str(b.get("name", "")), "title": clip(title) if isinstance(title, str) else "", "detail": clip(arg)})
            continue
        text = b.get("thinking") if kind == "thinking" else b.get("text") if kind == "text" else ""
        if isinstance(text, str) and text.strip():
            entries.append({"kind": "text", "text": clip(text)})
    return entries


NAME_BAD = re.compile(r"[^0-9A-Za-z_\-\u3040-\u30ff\u3400-\u9fff々ー]")


def set_title(folder, title):
    from snapshot import read_jsonc
    path = os.path.join(folder, "work.jsonc")
    title = " ".join(title.split())[:80]
    with folder_lock(folder):
        meta = read_jsonc(path)
        meta["title"] = title
        write_json_atomic(path, meta)
    HUB.publish(kind="meta")
    return title


LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def clean_logins(names, limit=10):
    out = []
    for n in names if isinstance(names, list) else []:
        if isinstance(n, str) and LOGIN_RE.match(n) and n not in out:
            out.append(n)
    return out[:limit]


def read_reviewers(folder):
    from snapshot import read_jsonc
    return clean_logins(read_jsonc(os.path.join(folder, "work.jsonc")).get("reviewers"))


def set_reviewers(folder, names):
    from snapshot import read_jsonc
    path = os.path.join(folder, "work.jsonc")
    names = clean_logins(names)
    with folder_lock(folder):
        meta = read_jsonc(path)
        meta["reviewers"] = names
        write_json_atomic(path, meta)
    HUB.publish(kind="meta")
    return names


def candidate_reviewers(path):
    try:
        with open(path, encoding="utf-8") as f:
            return clean_logins(json.load(f).get("reviewers"), 200)
    except (OSError, ValueError, AttributeError):
        return []


TEMPLATE_KEYS = ("title", "kind", "owner", "group", "body")


def read_template(path):
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f).get("template")
    except (OSError, ValueError, AttributeError):
        return []
    return [{k: v for k, v in item.items() if k in TEMPLATE_KEYS} for item in items[:50] if isinstance(item, dict) and isinstance(item.get("title"), str)] if isinstance(items, list) else []


def create_work(title, repo, template=None):
    title = NAME_BAD.sub("", title.replace(" ", "").replace("\u3000", ""))[:35]
    repo = NAME_BAD.sub("", repo).replace("_", "")[:20] or "misc"
    if not title:
        return None
    stamp = time.strftime("%Y%m%d_%H%M")
    name = f"{stamp}_{repo}_{title}"
    folder = os.path.join(CFG.work_root, name)
    n = 1
    while os.path.exists(folder):
        n += 1
        folder = os.path.join(CFG.work_root, f"{name}-{n}")
    os.makedirs(folder)
    write_json_atomic(os.path.join(folder, "work.jsonc"), {"title": title, "repo": repo, "summary": ""})
    if template:
        import timeline
        try:
            timeline.apply(folder, [{"op": "add", **item} for item in template], "human")
        except timeline.TimelineError:
            pass
    return os.path.basename(folder)


class Manager:
    def __init__(self):
        self.works = {}
        self.lock = threading.Lock()
        self.draining = False
        self.stopping = threading.Event()

    def folders(self):
        folders = [CFG.work_root]
        for meta in glob.glob(os.path.join(CFG.work_root, "*", "work.jsonc")):
            folder = os.path.dirname(meta)
            if not os.path.islink(folder):
                folders.append(folder)
        return folders

    def work(self, folder):
        with self.lock:
            return self.works.setdefault(folder, Work(folder))

    def resolve(self, name):
        if not name or "/" in name or name.startswith("."):
            return None
        folder = os.path.join(CFG.work_root, name)
        if os.path.isfile(os.path.join(folder, "work.jsonc")) and not os.path.islink(folder):
            return folder
        return None

    def step(self, folder):
        work = self.work(folder)
        if self.draining or work.busy:
            return
        if work.alive() and read_model(folder) != work.applied_model:
            log(work.name, "モデルか effort が変わったので起動し直す", read_model(folder))
            try:
                work.stop()
                work.start()
            except Exception as e:
                log(work.name, "起動し直しに失敗", e)
            return
        if pending_comments(folder):
            if not work.alive() and sid_running(work.session_id()):
                return
            with self.lock:
                if work.busy:
                    return
                work.busy = True
            work.thread = threading.Thread(target=work.run, daemon=True)
            work.thread.start()
            work.publish_state()
        elif work.alive() and work.bg_count <= 0 and time.time() - work.last_active > CFG.idle_stop:
            log(work.name, "使われていないので止める")
            work.stop()

    def kick(self, name):
        folder = self.resolve(name)
        if folder:
            try:
                self.step(folder)
            except Exception as e:
                log("kick 失敗", name, repr(e))

    def scan_loop(self):
        while not self.stopping.is_set():
            for folder in self.folders():
                if folder == CFG.work_root:
                    continue
                try:
                    self.step(folder)
                except Exception as e:
                    log("巡回の失敗", folder, repr(e))
            self.stopping.wait(CFG.poll)

    def watch_loop(self):
        """外から書かれた変更を画面へ知らせる。notify や comments_cli.py、claude 自身が成果物を書き換えたときに効く。"""
        seen = {}
        first = True
        while not self.stopping.is_set():
            for folder in self.folders():
                name = os.path.basename(folder)
                for rel in self.watched(folder):
                    path = os.path.join(folder, rel)
                    try:
                        stamp = os.stat(path).st_mtime_ns
                    except OSError:
                        stamp = None
                    if seen.get(path, stamp) != stamp and not first:
                        base = os.path.basename(rel)
                        if base == "comments.jsonc":
                            HUB.publish(kind="comments", name=name)
                        elif rel.endswith(".html"):
                            HUB.publish(kind="doc", name=name, path=rel)
                        else:
                            HUB.publish(kind="meta", name=name)
                    seen[path] = stamp
            first = False
            self.stopping.wait(CFG.watch)

    @staticmethod
    def watched(folder):
        found = ["comments.jsonc", "work.jsonc", "run-contract.jsonc"]
        if folder == CFG.work_root:
            found += ["board.json"]
        try:
            for entry in os.scandir(folder):
                if entry.is_file() and entry.name.endswith(".html"):
                    found.append(entry.name)
                elif entry.is_dir() and not entry.name.startswith("."):
                    with contextlib.suppress(OSError):
                        found.extend(entry.name + "/" + sub.name for sub in os.scandir(entry.path) if sub.name.endswith(".html"))
        except OSError:
            pass
        return found

    def busy_names(self):
        return [t.name for t in self.works.values() if t.busy]

    def start(self):
        threading.Thread(target=self.scan_loop, daemon=True).start()
        threading.Thread(target=self.watch_loop, daemon=True).start()

    def shutdown(self):
        self.stopping.set()
        for work in list(self.works.values()):
            work.stop()
