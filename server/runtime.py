"""サーバー全体で使う設定、記録、画面への通知。"""
from pathlib import Path
import datetime
import os
import threading
import time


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
