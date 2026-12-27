"""作業ごとの claude をまとめて見張る。ほかのモジュールが使う名前は、ここからも取れる。"""
import contextlib
import glob
import os
import threading
import time

import autopilot
import rewind
from claude_session import Work, progress_entries, read_model, sid_running
from comment_store import append_comment, cancel_queued, pending_comments, read_comments, set_status, write_comments, write_json_atomic
from runtime import CFG, CHAT_THREAD, EFFORTS, HUB, MODELS, MODEL_FILE, log
from work_meta import candidate_reviewers, create_work, read_reviewers, read_template, set_reviewers, set_title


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
        autopilot.tick(self, work)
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

    def rewind(self, folder, created, files):
        work = self.work(folder)
        with self.lock:
            if self.draining or work.busy or work.running() or work.background():
                raise rewind.RewindError(409, "作業中は戻せません")
            work.busy = True
        try:
            return rewind.rewind(work, created, files)
        finally:
            work.busy = False
            work.publish_state()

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
