#!/bin/bash
# コマンドを実行し、完了か失敗を作業ディレクトリの会話へ、未返信の通知として書く。
# 出力は画面に流しつつログへ残し、通知にそのパスを添える。
#   run_and_report.sh [-t <作業ディレクトリ>] <コマンド> [引数...]
# -t を省くか、ディレクトリが無いときは、通知を標準エラーに出すだけにする。
set -u
here=$(cd "$(dirname "$0")" && pwd)
target=""
if [ "${1:-}" = -t ]; then
  [ $# -ge 3 ] || { echo "run_and_report: -t には送り先とコマンドが必要です" >&2; exit 2; }
  target="$2"
  shift 2
fi
[ $# -gt 0 ] || { echo "run_and_report: 実行するコマンドを指定してください" >&2; exit 2; }

log=$(mktemp "${TMPDIR:-/tmp}/run-and-report.XXXXXX") || exit 1
"$@" 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}

cmdline=$(python3 -I -c 'import shlex, sys; sys.stdout.buffer.write(shlex.join(sys.argv[1:]).encode("utf-8", "replace"))' "$@")
if [ "$rc" -eq 0 ]; then
  message="「${cmdline}」の実行が完了しました。出力は ${log} に保存しています"
else
  message="「${cmdline}」の実行が失敗しました。終了コードは ${rc} です。出力は ${log} に保存しています"
fi

if [ -n "$target" ] && [ -d "$target" ]; then
  python3 -I "$here/comments_cli.py" notice "$target" "$message"
else
  echo "$message" >&2
fi
exit "$rc"
