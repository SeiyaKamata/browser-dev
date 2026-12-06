#!/usr/bin/env python3
"""レビュー HTML を置く作業置き場の絶対パスを 1 行で出す。

browser-dev のサーバーが起動した claude は、環境変数 CLAUDE_WORK_ROOT を持つ。
無ければ ~/Develop/_work を出す。
"""
import os

print(os.environ.get("CLAUDE_WORK_ROOT") or os.path.expanduser("~/Develop/_work"))
