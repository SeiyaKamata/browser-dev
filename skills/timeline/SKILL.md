---
name: timeline
description: 作業の手順書 timeline.jsonc を、bdev-timeline で書き換える。計画が決まったら手順書を作り、進めながら状態と結果を更新する。人が画面で同じ手順書を直すので、ファイルを直接編集せず、必ずこのコマンドを通す。
---

# timeline

作業ごとに 1 枚の手順書を持つ。項目を上から下へ 1 本の線に並べる。段階の境目は関門で表す。順序は、線の上の位置で表す。画面は `work-index-timeline.html`。サーバーがテンプレートを返すので、作業ディレクトリには置かない。

## 前提

- 環境変数 `CLAUDE_WORK_DIR` が作業ディレクトリを指す。`bdev-timeline` は `claude --plugin-dir` で起動した claude の PATH にある
- 正本は `$CLAUDE_WORK_DIR/timeline.jsonc`。直接は読み書きしない。読むのは `bdev-timeline show`
- 書き込みはサーバーと同じロックを通る。人が同時に画面で直しても壊れない

## 持ち分

- 人は、題、本文、順序、関門の承認、人の指示を持つ
- claude は、状態、結果、PR の URL、成果物の紐づけを持つ
- 人が直した題や順序を、claude が書き戻さない。直したいときは会話で聞く

## 手順

### Step 1: 裏取りと計画の項目を置く

作業を始めたら、最初に、裏取りと計画の項目を足す。計画の承認は関門にする。

```
bdev-timeline add "前提を実コードで確かめる"
bdev-timeline add "計画の承認" --kind gate
```

### Step 2: 計画の結果から、続きを生成する

PR ごとに、実装、CodeRabbit のレビュー、自分のレビュー、PR 生成、レビュー待ちの項目を、順に足す。

最後に、Ready への昇格を関門で置く。

PR ごとの項目には、`--group "PR1"` を付ける。同じ群の項目が続けば、画面が 1 行に畳んで、完了の数と、いまの項目を出す。付けない項目は、単体のままになる。題には、群の名前を書かない。

```
bdev-timeline add "実装" --group "PR1"
bdev-timeline add "CodeRabbit を回す" --group "PR1"
bdev-timeline add "実装" --group "PR2"
```


### Step 3: 進めながら状態を更新する

項目に着手する前と、done にする前に、必ず `bdev-timeline show` を読み直す。人は、いつでも項目に「人の指示」を書き足す。指示があれば、本文より先にそれに従う。指示を消したり書き換えたりしない。従った内容は、結果に書く。指示が今の作業と食い違うときは、その項目を blocked にして、理由を書く。

```
bdev-timeline doing i7
bdev-timeline done i7 "結果を 1 行で"
bdev-timeline blocked i7 "止まった理由"
bdev-timeline set i7 pr=https://github.com/org/repo/pull/1
bdev-timeline set i7 files=plan.html,review-pr1.html
```

`files` には、作業ディレクトリ直下の html のファイル名を書く。項目のカードに、その html へのリンクが出る。計画や diff html を作ったら、作った工程の項目に紐づける。

着手するときに doing、終わったら done と結果を書く。関門は、人が画面で承認するまで進めない。

## PR の項目

PR は、種類が `pr` の項目で表す。`gh pr create` が成功すると、hook が `.prs.jsonc` に足し、同時に手順書へ PR の項目も足す。手で足すなら、次のとおり。

```
bdev-timeline add "repo #123" --kind pr --pr https://github.com/org/repo/pull/123
```

まだ PR がない計画の段階では、URL なしで足す。PR を作ると、hook が、URL のない最初の PR の項目に URL を紐づける。

```
bdev-timeline add "認証の移行" --kind pr
```

PR を作る前の段階、つまり実装、自分のレビュー、CodeRabbit のローカルレビュー、ローカル QA は、GitHub に情報がないので、自分で書く。終わったら done、進めているなら doing、要らないなら skip にする。

```
bdev-timeline stage i7 impl done
bdev-timeline stage i7 rabbit doing
bdev-timeline stage i7 self skip
bdev-timeline stage i7 qa done
```

PR の項目の状態は、橋が GitHub から取って画面に出す。CI、レビュー、Ready までの 7 段階は、自分で書き換えない。

## 担当

各項目は、担当が AI か人かを持つ。画面は、題の前に「AI」か「人」の印を出す。
人が行う項目は、`--owner human` を付ける。承認、実機での確認、人にしかできない操作が当たる。
関門は、既定で人になる。それ以外は、既定で AI になる。

```
bdev-timeline add "STG で表示を確かめる" --owner human
bdev-timeline set i7 owner=human
```

## 守ること

- 関門を自分で done にしない
- 項目を消すのは人。claude は、不要になった項目を blocked にして理由を書く
- 画面に出ない情報は、結果に書かない。長い調査は HTML に書き、結果にはそのパスだけを書く
