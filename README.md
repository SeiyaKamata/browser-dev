# browser-dev

ブラウザの会話欄で Claude と開発を進める仕組み。橋と cmdserver を 1 つにした統合サーバー `server/main.py` を中心にする。

| 部品 | 場所 | 役目 |
| --- | --- | --- |
| サーバー | `server/main.py` ほか | 起動は `main.py`、HTTP の土台は `http_server.py`、API は `routes.py` が振り分けて `api_works.py` `api_prs.py` `api_queue.py`、一覧と統合は `snapshot.py`、依頼の積み順は `command_queue.py`、端末は `terminal.py`、PR は `prs.py`、作業ごとの claude は `claude_session.py`、それをまとめるのが `works.py`、会話の保存は `comment_store.py`、作業の情報は `work_meta.py`、共通の設定と通知は `runtime.py` |
| 画面 | `server/web/` | `index.html` は骨組み。実体は `ui/app/` の ES モジュール。成果物ページに入るコメント UI は `comments.js` が `ui/main.js` を読み込む。端末の画面もここ |
| 手順書 | `templates/work-index-timeline.html` | 骨組みだけ。実体は `server/web/ui/timeline/`。読み書きは `timeline.py`、PR の段階は `prstages.py`、成果物のアーカイブは `archive.py` |
| bdev-timeline | `bin/bdev-timeline` | 手順書を競合しない形で読み書きする。claude が使う |
| bdev-request | `bin/bdev-request` | 標準入力のコマンドを、画面の待ちの依頼に積む。サーバーが起動した claude の PATH に入る |
| run_and_report.sh | `server/run_and_report.sh` | 依頼を実行し、完了か失敗を作業ディレクトリの会話へ書く。サーバーが依頼の実行に使う |
| comments_cli.py | `server/comments_cli.py` | comments.jsonc を壊さず書く。notify が外から呼ぶ |
| skill | `skills/` | `command-request` コマンド依頼、`plan-html` 計画、`review-html` 差分のレビュー、`qa-html` QA、`timeline` 手順書の更新 |

画面と成果物ページはサーバーの API だけを呼ぶ。ファイル経由の受け渡しはない。作業の詳細は `GET /api/works/<名前>`。

サーバーは 2 つのポートで待つ。画面側が 8770、成果物側が 8771。成果物の JavaScript からコマンド実行を呼べないようにするため。

## 使い方

会社の設定がマーケットプレイスを絞っているため、プラグインは `--plugin-dir` で直接読む。

```
claude --plugin-dir ~/Develop/kamata/repos/browser-dev
```

常駐部分は plugin の外にある。`_work/bin/comments_cli.py` へ symlink を張り、plist を作る。

```
python3 -I install.py --dry-run
python3 -I install.py --load
```

- `--work-root` の既定は `~/Develop/_work`、`--cwd` の既定は `~/Develop`
- plist は repo の実パスを指す。コードを直したら `launchctl kickstart -k gui/$(id -u)/local.browser-dev` で反映する
- トークンは `~/.local/state/browser-dev/token`

Linux では `install.py` を使わず、systemd の user unit `~/.config/systemd/user/browser-dev.service` で `server/main.py` を起動する。unit はこの repo に入っていない。コードを直したら `systemctl --user restart browser-dev.service` で反映する。

`server/web/` と `templates/` は要求のたびに読むので、保存した時点で画面に出る。`server/*.py` は再起動するまで古いまま。

## 外から参照される URL

生成済みの成果物の HTML が、`/_work/` の下の `comments.js`、`ui/`、`assets/`、`work-index-timeline.html` を参照する。移動すると過去の成果物が壊れる。`server/tests/test_public_urls.py` で確かめる。

## 設定

- 端末の画面に出す定型コマンドは `~/.config/browser-dev/presets.json` に書く。形は `{"キー": {"label": "表示名", "body": "コマンド"}}`。無ければ何も出ない
- PR 一覧は `gh` で自分が author の open な PR を取る。`--prs-query org:my-org` で検索条件を足せる。`--prs-interval 0` で止める
- 履歴は `--state-dir` の下に置く。既定は `~/.local/state/browser-dev`
- `--state-dir` の下の `settings.json` に、次の 2 つを書ける。無ければ何も出ない。直したら橋の再起動は要らず、次の操作から効く
  - `reviewers`: レビュアーの候補の GitHub ユーザー名の配列。先頭の 4 人が、タイムラインのメニューにボタンで出る
  - `template`: 新しい作業の手順書のひな形。`{"title": "計画", "kind": "step", "owner": "ai", "group": "フェーズ 1"}` の配列で、`title` 以外は省ける。作業を作るときに、この項目が手順書へ入る

## 試験

```
python3 -m unittest discover -s server/tests
node --test "server/tests/js/*.test.mjs"
```

## コメントの状態

人のコメントは、`open` が未返信、`answered` が返信済み、`cancelled` が取り消し。Claude の返信は `done`。
