import datetime
import hashlib
import json
import os
import re
import subprocess
import threading
from pathlib import Path

NAME_RE = re.compile(r"^(\d{14})-([\w][\w:.-]*)\.sh$")
WORK_ROOT = Path(os.environ.get("WORK_ROOT") or os.path.expanduser("~/Develop/_work"))
CM_PY = Path(__file__).resolve().parent / "comments_cli.py"
MAX_CMD = 64 * 1024
MAX_LOG = 64 * 1024


class QueueError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def target_of(token):
    if token == WORK_ROOT.name:
        return str(WORK_ROOT)
    if (WORK_ROOT / token).is_dir():
        return str(WORK_ROOT / token)
    return token


TITLE_RE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"')


def title_of(work_dir):
    try:
        m = TITLE_RE.search((work_dir / "work.jsonc").read_text(encoding="utf-8"))
        return json.loads('"' + m.group(1) + '"') if m else work_dir.name
    except (OSError, ValueError):
        return work_dir.name


def origin_of(token):
    if token == WORK_ROOT.name:
        return "受付 (_work)"
    if (WORK_ROOT / token).is_dir():
        return f"{title_of(WORK_ROOT / token)} ({token})"
    return token


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def counts_of(names):
    counts = {}
    for name in names:
        m = NAME_RE.match(name)
        if m:
            counts[m.group(2)] = counts.get(m.group(2), 0) + 1
    return counts


class Queue:
    def __init__(self, root, notify):
        self.pending = Path(root) / "pending"
        self.done = Path(root) / "done"
        self.logs = Path(root) / "logs"
        self.notify = notify
        self.on_change = lambda: None

    def _locate(self, item_id):
        m = NAME_RE.match(item_id) if isinstance(item_id, str) else None
        if not m:
            raise QueueError(400, "bad id")
        return self.pending / item_id, m.group(2)

    def _set_status(self, item_id, **fields):
        self.logs.mkdir(parents=True, exist_ok=True)
        path = self.logs / (item_id + ".status.json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(fields, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        self.on_change()

    def _get_status(self, item_id):
        try:
            return json.loads((self.logs / (item_id + ".status.json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def history(self, limit=30):
        items = []
        if not self.done.is_dir():
            return items
        limit = max(1, min(int(limit), 300))
        for path in sorted(self.done.glob("*.sh"), reverse=True)[:limit]:
            m = NAME_RE.match(path.name)
            if not m:
                continue
            try:
                body = path.read_bytes()[:MAX_CMD].decode("utf-8", errors="replace")
            except OSError:
                continue
            status = self._get_status(path.name)
            items.append({
                "id": path.name,
                "origin": origin_of(m.group(2)),
                "body": body,
                "state": status.get("state", "unknown"),
                "rc": status.get("rc"),
                "started": status.get("started"),
                "ended": status.get("ended"),
                "has_log": (self.logs / (path.name + ".log")).exists(),
            })
        return items

    def _read(self, path):
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise QueueError(404, "gone")
        if len(data) > MAX_CMD:
            raise QueueError(413, "command too large")
        return data

    def list(self):
        items = []
        if not self.pending.is_dir():
            return items
        for path in sorted(self.pending.glob("*.sh")):
            m = NAME_RE.match(path.name)
            if not m:
                continue
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                continue
            if len(data) > MAX_CMD:
                continue
            items.append({"id": path.name, "pane": m.group(2), "origin": origin_of(m.group(2)), "body": data.decode("utf-8", errors="replace"), "sha": digest(data)})
        return items

    def counts(self):
        return counts_of(p.name for p in self.pending.glob("*.sh")) if self.pending.is_dir() else {}

    def add(self, body, origin):
        if not NAME_RE.match(f"00000000000000-{origin}.sh"):
            raise QueueError(400, "bad origin")
        data = body.encode("utf-8")
        for path in self.pending.glob("*.sh"):
            m = NAME_RE.match(path.name)
            if m and m.group(2) == origin and path.read_bytes() == data:
                raise QueueError(409, "already queued")
        self.pending.mkdir(parents=True, exist_ok=True)
        tmp = self.pending.parent / f".add.{os.getpid()}.{threading.get_ident()}"
        tmp.write_bytes(data)
        try:
            stamp = datetime.datetime.now()
            for _ in range(10):
                name = f"{stamp:%Y%m%d%H%M%S}-{origin}.sh"
                try:
                    os.link(tmp, self.pending / name)
                    self.on_change()
                    return {"id": name, "pane": origin}
                except FileExistsError:
                    stamp += datetime.timedelta(seconds=1)
            raise QueueError(500, "could not allocate name")
        finally:
            tmp.unlink(missing_ok=True)

    def _verify(self, item_id, sha):
        path, pane = self._locate(item_id)
        data = self._read(path)
        if not isinstance(sha, str) or digest(data) != sha:
            raise QueueError(409, "changed since displayed")
        return path, pane, data

    def run(self, item_id, sha):
        path, pane, data = self._verify(item_id, sha)
        try:
            body = data.decode("utf-8")
        except UnicodeDecodeError:
            raise QueueError(400, "not utf-8")
        self.done.mkdir(parents=True, exist_ok=True)
        self.logs.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(path, self.done / item_id)
        except FileNotFoundError:
            raise QueueError(409, "already taken")
        log = open(self.logs / (item_id + ".log"), "wb")
        started = now_iso()
        self._set_status(item_id, state="running", started=started)
        try:
            proc = subprocess.Popen(
                [self.notify, "-t", target_of(pane), "zsh", "-ic", body],
                cwd=str(Path.home()),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as e:
            log.close()
            self._set_status(item_id, state="failed", rc=None, started=started, ended=now_iso())
            raise QueueError(500, f"spawn failed: {e}")
        log.close()

        def finish():
            rc = proc.wait()
            self._set_status(item_id, state="ok" if rc == 0 else "failed", rc=rc, started=started, ended=now_iso())

        threading.Thread(target=finish, daemon=True).start()
        return {"id": item_id, "pane": pane}

    def run_pty(self, item_id, sha, spawn):
        path, pane, data = self._verify(item_id, sha)
        try:
            body = data.decode("utf-8")
        except UnicodeDecodeError:
            raise QueueError(400, "not utf-8")
        self.done.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(path, self.done / item_id)
        except FileNotFoundError:
            raise QueueError(409, "already taken")
        try:
            session = spawn([self.notify, "-t", target_of(pane), "zsh", "-ic", body])
            self._set_status(item_id, state="terminal", started=now_iso())
        except BaseException:
            os.rename(self.done / item_id, path)
            raise
        return {"id": item_id, "pane": pane, "session": session.id}

    def reject(self, item_id, sha, reason=""):
        path, pane, data = self._verify(item_id, sha)
        try:
            path.unlink()
        except FileNotFoundError:
            raise QueueError(409, "already taken")
        self.on_change()
        reason = reason.strip()[:500] if isinstance(reason, str) else ""
        notified = False
        target = target_of(pane)
        if os.path.isdir(target):
            body = data.decode("utf-8", errors="replace")
            try:
                subprocess.run(
                    ["python3", "-I", str(CM_PY), "notice", target, f"「{body}」の実行が拒否されました" + (f"。理由: {reason}" if reason else "")],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                notified = True
            except (OSError, subprocess.TimeoutExpired):
                pass
        return {"id": item_id, "pane": pane, "notified": notified}

    def log(self, item_id):
        m = NAME_RE.match(item_id) if isinstance(item_id, str) else None
        if not m:
            raise QueueError(400, "bad id")
        path = self.logs / (item_id + ".log")
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise QueueError(404, "no log")
        return {"id": item_id, "truncated": len(data) > MAX_LOG, "output": data[-MAX_LOG:].decode("utf-8", errors="replace")}
