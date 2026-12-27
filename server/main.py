#!/usr/bin/env python3
import argparse
import json
import os
import re
import secrets
import signal
import sys
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import autopilot
import command_queue
import prs
import terminal
import works
from http_server import HOST, QuietServer
from routes import make_handler


def load_token(path):
    path = Path(path)
    try:
        if path.stat().st_mode & 0o077 == 0:
            saved = path.read_text(encoding="utf-8").strip()
            if len(saved) >= 32:
                return saved
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(fresh)
    os.chmod(path, 0o600)
    return fresh


def load_presets(path):
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    presets = {}
    for key, spec in raw.items() if isinstance(raw, dict) else []:
        if isinstance(spec, dict) and isinstance(spec.get("label"), str) and isinstance(spec.get("body"), str):
            presets[str(key)] = {"label": spec["label"], "body": spec["body"].rstrip("\n") + "\n", "origin": "画面"}
    return presets


def queue_watch(app):
    """bdev-request のように、サーバーの外で積まれた依頼を画面へ知らせる。"""
    manager = app["manager"]
    queue = app["queue"]
    last = None
    while not manager.stopping.is_set():
        try:
            names = sorted(p.name for p in queue.pending.glob("*.sh")) if queue.pending.is_dir() else []
        except OSError:
            names = last
        if last is not None and names != last:
            works.HUB.publish(kind="queue", pending=len(names), counts=command_queue.counts_of(names))
        last = names
        manager.stopping.wait(1.0)


WILDCARDS = ("0.0.0.0", "::", "")
HOST_NAME = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?")


def drain_watcher(app, server):
    manager = app["manager"]
    while not manager.stopping.is_set():
        if manager.draining and not manager.busy_names():
            works.log("drain 完了。終了する")
            threading.Thread(target=server.shutdown, daemon=True).start()
            return
        time.sleep(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--host", action="append", default=None, help="127.0.0.1 に加えて待ち受けるアドレス。複数指定できる。暗号化されない通信なので、VPN の中のアドレスなど、信頼できる経路だけを指定する")
    ap.add_argument("--allow-host", action="append", default=[], help="Host ヘッダで受け付ける名前やアドレス。複数指定できる。--host で指定したアドレスは、自動で許す")
    ap.add_argument("--artifact-port", type=int, default=None, help="成果物を配るポート。既定は --port の次")
    ap.add_argument("--work-root", required=True)
    ap.add_argument("--cwd", default=str(Path.home()))
    ap.add_argument("--token-file", default=None)
    ap.add_argument("--audit", default=str(BASE / "audit.log"))
    ap.add_argument("--claude", default="claude", help="claude の実行ファイル。試験では偽物を指す")
    state_home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    ap.add_argument("--queue-root", default=str(Path(state_home) / "notify-queue"))
    ap.add_argument("--notify", default=str(BASE / "run_and_report.sh"), help="依頼を実行して結果を会話へ書く実行ファイル")
    ap.add_argument("--state-dir", default=str(Path.home() / ".local" / "state" / "browser-dev"), help="PR 一覧の履歴などを置く場所")
    ap.add_argument("--prs-interval", type=int, default=60, help="PR を取りに行く間隔の秒数。0 で取りに行かない")
    ap.add_argument("--prs-query", default="", help="PR の検索に足す条件。例 org:my-org")
    ap.add_argument("--presets", default=str(Path.home() / ".config" / "browser-dev" / "presets.json"), help="端末の画面に出す定型コマンド。無ければ空")
    ap.add_argument("--web-dir", default=str(BASE / "web"), help="サーバーが配る画面ファイルの置き場")
    args = ap.parse_args()

    work_root = str(Path(args.work_root).resolve())
    works.CFG.work_root = work_root
    works.CFG.cwd = args.cwd
    works.CFG.claude_cmd = args.claude.split()
    token = load_token(args.token_file) if args.token_file else secrets.token_urlsafe(32)
    manager = works.Manager()
    command_requests = command_queue.Queue(args.queue_root, args.notify)
    autopilot.configure(command_requests)
    command_queue.WORK_ROOT = Path(work_root)
    command_queue.CM_PY = BASE / "comments_cli.py"
    app = {
        "port": args.port, "artifact_port": args.artifact_port or args.port + 1, "token": token, "manager": manager, "work_root": work_root, "web_dir": args.web_dir, "audit": args.audit,
        "settings": str(Path(args.state_dir) / "settings.json"), "queue": command_requests, "sessions": terminal.Manager(), "presets": load_presets(args.presets),
        "prs": prs.Watcher(Path(args.state_dir) / "prs.json", manager.stopping, args.prs_interval, args.prs_query),
    }
    def notify_work(task, text):
        folder = Path(work_root) / task
        if folder.is_dir():
            subprocess.run([sys.executable, "-I", str(BASE / "comments_cli.py"), "notice", str(folder), text], timeout=20, check=False)

    app["prs"].notify = notify_work
    app["prs"].work_root = work_root
    app["prs"].migrate_legacy()
    app["queue"].on_change = lambda: works.HUB.publish(kind="queue", pending=len(app["queue"].list()), counts=app["queue"].counts())
    threading.Thread(target=queue_watch, args=(app,), daemon=True).start()
    if args.prs_interval > 0:
        threading.Thread(target=app["prs"].run, daemon=True).start()
    extra = args.host or []
    binds = list(dict.fromkeys(extra if any(h in WILDCARDS for h in extra) else [HOST, *extra]))
    allow = [h.lower() for h in args.allow_host]
    bad = [h for h in allow if not HOST_NAME.fullmatch(h)]
    if bad:
        ap.error(f"--allow-host には、ポートや空白を含まない名前かアドレスを指定してください: {', '.join(bad)}")
    app["allow_hosts"] = [h for h in dict.fromkeys([*binds, *allow]) if h not in WILDCARDS]
    handler = make_handler(app)
    servers = [(QuietServer((h, args.port), handler), QuietServer((h, app["artifact_port"]), handler)) for h in binds]
    server = servers[0][0]
    for i, (main_server, art_server) in enumerate(servers):
        threading.Thread(target=art_server.serve_forever, daemon=True).start()
        if i:
            threading.Thread(target=main_server.serve_forever, daemon=True).start()
    manager.start()

    def stop(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    threading.Thread(target=drain_watcher, args=(app, server), daemon=True).start()
    shown = binds[0] if binds[0] not in WILDCARDS else HOST
    print(f"listening: http://{shown}:{args.port}/login?t={token}", flush=True)
    print(f"成果物: http://{shown}:{app['artifact_port']}/_work/  Cookie は同じ", flush=True)
    outside = [h for h in binds if h not in (HOST, "localhost", "::1")]
    if outside:
        print(f"注意: {', '.join(outside)} でも待ち受けています。通信は暗号化されません。信頼できる経路だけで使ってください。受け付ける Host: {', '.join(app['allow_hosts'])}", flush=True)
    try:
        server.serve_forever()
    finally:
        art_server.shutdown()
        manager.shutdown()


if __name__ == "__main__":
    sys.exit(main())
