#!/bin/bash
# notify の代わり。-t <送り先> <コマンド...> を受けて、コマンドを実行するだけ
if [ "$1" = "-t" ]; then shift 2; fi
exec "$@"
