#!/usr/bin/env python3
"""comments_cli.py を作業置き場へ symlink し、launchd の plist を作る。標準ライブラリだけで動く。

常駐プロセスは plugin のキャッシュを通さず、この repo の実パスを直接指す。
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
HOME = Path.home()
LABELS = {"local.browser-dev.plist": "local.browser-dev"}


def run_path(python3):
    dirs = [str(Path(shutil.which(t)).parent) for t in ("claude", "node") if shutil.which(t)]
    dirs += [str(Path(python3).parent), f"{HOME}/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    return ":".join(dict.fromkeys(dirs))


def link(src, dest, dry):
    if dest.is_symlink():
        if dest.resolve() == src.resolve():
            print("同じ    ", dest)
            return
        print("付替え  ", dest, "->", src)
        if not dry:
            dest.unlink()
    elif dest.exists():
        print("残す    ", dest, "実体があるので触らない。退避してからやり直す")
        return
    else:
        print("張る    ", dest, "->", src)
    if not dry:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(src)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-root", default=str(HOME / "Develop" / "_work"))
    ap.add_argument("--cwd", default=str(HOME / "Develop"), help="作業の claude を起動する場所。リポジトリの親にする")
    ap.add_argument("--python3", default=shutil.which("python3") or "/usr/bin/python3")
    ap.add_argument("--launch-agents", default=str(HOME / "Library" / "LaunchAgents"))
    ap.add_argument("--load", action="store_true", help="plist を launchctl に読み込む。既に動いていれば入れ直す")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    work_root = Path(a.work_root)
    values = {"REPO": str(REPO), "HOME": str(HOME), "WORK_ROOT": str(work_root), "CWD": a.cwd.rstrip("/"),
              "PYTHON3": a.python3, "PATH": run_path(a.python3)}

    link(REPO / "server" / "comments_cli.py", work_root / "bin" / "comments_cli.py", a.dry_run)

    agents = Path(a.launch_agents)
    for tpl in sorted((REPO / "launchd").glob("*.plist")):
        text = tpl.read_text(encoding="utf-8")
        for k, v in values.items():
            text = text.replace("{{" + k + "}}", v)
        dest = agents / tpl.name
        if dest.exists() and dest.read_text(encoding="utf-8") == text:
            print("同じ    ", dest)
        else:
            print("置く    ", dest)
            if not a.dry_run:
                agents.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8")
        if a.load and not a.dry_run:
            uid = os.getuid()
            subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABELS[tpl.name]}"], stderr=subprocess.DEVNULL)
            subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(dest)], check=True)
            print("読込    ", LABELS[tpl.name])

    if not a.dry_run:
        (HOME / ".local" / "state" / "browser-dev").mkdir(parents=True, exist_ok=True)


if __name__ == "__main__":
    sys.exit(main())
