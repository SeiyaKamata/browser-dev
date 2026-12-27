import fcntl
import os
import secrets
import select
import signal
import struct
import subprocess
import termios
import threading
import time
import pty

MAX_SESSIONS = 8
MAX_BUFFER = 512 * 1024
MAX_LIFETIME = 3600
KEEP_EXITED = 600
MAX_INPUT = 16 * 1024
MIN_SIZE, MAX_SIZE = 5, 500


class PtyError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def clamp_size(cols, rows):
    try:
        cols, rows = int(cols), int(rows)
    except (TypeError, ValueError):
        raise PtyError(400, "bad size")
    if not (MIN_SIZE <= cols <= MAX_SIZE and MIN_SIZE <= rows <= MAX_SIZE):
        raise PtyError(400, "bad size")
    return cols, rows


def set_winsize(fd, cols, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


class Session:
    def __init__(self, argv, cols, rows, cwd, persistent=False):
        self.persistent = persistent
        self.id = secrets.token_urlsafe(16)
        self.created = time.time()
        self.cond = threading.Condition()
        self.buf = bytearray()
        self.base = 0
        self.exited = False
        self.exit_code = None
        self.exited_at = None
        master, slave = pty.openpty()
        set_winsize(master, cols, rows)
        env = dict(os.environ, TERM="xterm-256color", COLUMNS=str(cols), LINES=str(rows))
        try:
            self.proc = subprocess.Popen(
                argv,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=cwd,
                env=env,
                preexec_fn=lambda: os.login_tty(slave),
            )
        except OSError:
            os.close(master)
            os.close(slave)
            raise
        os.close(slave)
        self.master = master
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            ready, _, _ = select.select([self.master], [], [], 0.5)
            if ready:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                with self.cond:
                    self.buf += data
                    if len(self.buf) > MAX_BUFFER:
                        drop = len(self.buf) - MAX_BUFFER
                        del self.buf[:drop]
                        self.base += drop
                    self.cond.notify_all()
            elif self.proc.poll() is not None:
                break
        code = self.proc.wait()
        try:
            os.close(self.master)
        except OSError:
            pass
        with self.cond:
            self.exit_code = code
            self.exited = True
            self.exited_at = time.time()
            self.cond.notify_all()

    def read_from(self, offset, timeout):
        with self.cond:
            if offset < self.base:
                offset = self.base
            end = self.base + len(self.buf)
            if offset >= end and not self.exited:
                self.cond.wait(timeout)
                if offset < self.base:
                    offset = self.base
                end = self.base + len(self.buf)
            data = bytes(self.buf[offset - self.base:]) if offset < end else b""
            return data, end, self.exited, self.exit_code

    def write(self, data):
        if self.exited:
            raise PtyError(410, "exited")
        if len(data) > MAX_INPUT:
            raise PtyError(413, "input too large")
        try:
            os.write(self.master, data)
        except OSError:
            raise PtyError(410, "exited")

    def resize(self, cols, rows):
        if self.exited:
            raise PtyError(410, "exited")
        try:
            set_winsize(self.master, cols, rows)
        except OSError:
            raise PtyError(410, "exited")

    def busy(self):
        if self.exited:
            return False
        # シェルの下にプロセスがあれば、& で裏に回したものも含めて動いているとみなす。調べられないときも同じ
        try:
            return subprocess.run(["pgrep", "-P", str(self.proc.pid)], stdout=subprocess.DEVNULL, timeout=2).returncode != 1
        except (OSError, subprocess.TimeoutExpired):
            return True

    def kill(self):
        if self.exited:
            return
        for sig in (signal.SIGHUP, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                return
            if sig == signal.SIGHUP:
                time.sleep(0.2)
                if self.proc.poll() is not None:
                    return


class Manager:
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()

    def _sweep(self):
        now = time.time()
        for sid, s in list(self.sessions.items()):
            if not s.exited and not s.persistent and now - s.created > MAX_LIFETIME:
                s.kill()
            if s.exited and s.exited_at and now - s.exited_at > KEEP_EXITED:
                del self.sessions[sid]

    def create(self, argv, cols, rows, cwd, persistent=False):
        cols, rows = clamp_size(cols, rows)
        with self.lock:
            self._sweep()
            if sum(1 for s in self.sessions.values() if not s.exited) >= MAX_SESSIONS:
                raise PtyError(429, "too many sessions")
            try:
                session = Session(argv, cols, rows, cwd, persistent)
            except OSError as e:
                raise PtyError(500, f"spawn failed: {e}")
            self.sessions[session.id] = session
            return session

    def shells(self):
        with self.lock:
            return [s.id for s in self.sessions.values() if s.persistent and not s.exited]

    def get(self, sid):
        session = self.sessions.get(sid) if isinstance(sid, str) else None
        if session is None:
            raise PtyError(404, "no such session")
        return session
