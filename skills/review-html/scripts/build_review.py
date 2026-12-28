#!/usr/bin/env python3
"""git の差分から、全体を 1 枚で読むレビュー HTML を作る。

使い方:
  build_review.py init  --worktree DIR [--base REF] --out-dir DIR
      meta.json と graph.json の雛形を作る。meta.json の order にファイルが並ぶので、
      読む順に並べ替えて組に分ける。fgraph には、差分から見つけた関数が入っている。
      その関数ごとに、使う側と使われる側を書く。
  build_review.py build --worktree DIR [--base REF] --out FILE
                        [--graph F] [--meta F]
  build_review.py scan  --worktree DIR [--base REF]
      差分で新しくなった、または変わった関数を、ファイルごとに一覧する。
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "template.html")


def git(worktree, *args):
    return subprocess.run(
        ["git", "-C", worktree, *args],
        check=True, capture_output=True, text=True,
    ).stdout


def resolve_base(worktree, base):
    if base:
        return base
    for ref in ("origin/HEAD", "origin/main", "origin/master", "origin/develop"):
        try:
            return git(worktree, "merge-base", ref, "HEAD").strip()
        except subprocess.CalledProcessError:
            continue
    sys.exit("基準が決められない。--base を渡してください。")


def common_prefix(paths):
    if not paths:
        return ""
    parts = [p.split("/")[:-1] for p in paths]
    pre = os.path.commonprefix(parts)
    return "/".join(pre) + "/" if pre else ""


def files_of(diff):
    return re.findall(r"^diff --git a/(.+?) b/", diff, re.M)


def load(path):
    if not path:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def collect(worktree, base):
    shas = git(worktree, "log", "--reverse", "--format=%H", f"{base}..HEAD").split()
    commits = []
    for sha in shas:
        commits.append({"sha": sha, "subject": git(worktree, "log", "-1", "--format=%s", sha).strip()})
    return commits, git(worktree, "diff", "--no-renames", base, "HEAD")


# ---- 関数の範囲 -------------------------------------------------------------
# 関数ごとに OK を付けるため、新しい側のファイルから、関数の始まりと終わりの行を数える。
# 対応は Go、TypeScript と JavaScript、Python、Ruby。ほかの言語は範囲が出ず、
# そのファイルは「関数なし」として、全体の差分で読む。

GO_RE = re.compile(r"^func\s+(?:\(\s*\w*\s*\*?\s*(\w+)(?:\[[^\]]*\])?\s*\)\s+)?(\w+)\s*[\(\[]")
JS_FN_RE = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)")
JS_CONST_RE = re.compile(r"^(?:export\s+)?const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\(|\w+\s*=>|function)")
PY_RE = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)")
RB_RE = re.compile(r"^(\s*)def\s+(?:self\.)?(\w+[?!=]?)")


def _closed(line):
    return line.count("{") == line.count("}") and line.rstrip().endswith(("}", "};", ");", ";"))


GO_TYPE_RE = re.compile(r"^type\s+(\w+)(?:\[[^\]]*\])?\s+\S")
GQL_TYPE_RE = re.compile(r"^(?:extend\s+)?(?:type|input|enum|interface|union|scalar)\s+(\w+)")


def _block_end(lines, i, closer):
    """i 行目から始まる塊の最後の行番号 (1 始まり)。開き括弧が無い、または同じ行で閉じていれば 1 行。"""
    if "{" not in lines[i] and not lines[i].rstrip().endswith(("(", ",")):
        return i + 1
    if lines[i].count("{") and lines[i].count("{") == lines[i].count("}"):
        return i + 1
    j = i + 1
    while j < len(lines) and not lines[j].startswith(closer):
        j += 1
    return min(j, len(lines) - 1) + 1


def ranges_gql(lines):
    out, i = [], 0
    while i < len(lines):
        m = GQL_TYPE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        k = i
        while k < len(lines) and "{" not in lines[k] and k - i < 12 and lines[k].strip():
            k += 1
        end = _block_end(lines, k, "}") if k < len(lines) and "{" in lines[k] else i + 1
        out.append({"sym": m.group(1), "start": i + 1, "end": end, "type": True})
        i = end
    return out


def ranges_go(lines):
    out, i = [], 0
    while i < len(lines):
        t = GO_TYPE_RE.match(lines[i])
        if t:
            end = _block_end(lines, i, "}")
            out.append({"sym": t.group(1), "start": i + 1, "end": end, "type": True})
            i = end
            continue
        m = GO_RE.match(lines[i])
        if not m:
            i += 1
            continue
        recv, name = m.group(1), m.group(2)
        start = i + 1
        if lines[i].rstrip().endswith("}") and lines[i].count("{") == lines[i].count("}"):
            end = start
        else:
            j = i + 1
            while j < len(lines) and not lines[j].startswith("}"):
                j += 1
            end = j + 1
        out.append({"sym": (recv + "." + name) if recv else name, "start": start, "end": end})
        i = end
    return out


def ranges_js(lines):
    out, i = [], 0
    while i < len(lines):
        m = JS_FN_RE.match(lines[i]) or JS_CONST_RE.match(lines[i])
        if not m:
            i += 1
            continue
        start = i + 1
        if _closed(lines[i]):
            end = start
        else:
            j = i + 1
            while j < len(lines) and not re.match(r"^[}\)]", lines[j]):
                j += 1
            end = j + 1
        out.append({"sym": m.group(1), "start": start, "end": end})
        i = end
    return out


def ranges_py(lines):
    out = []
    for i, line in enumerate(lines):
        m = PY_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        j = i + 1
        last = i
        while j < len(lines):
            t = lines[j]
            if t.strip() and len(t) - len(t.lstrip()) <= indent:
                break
            if t.strip():
                last = j
            j += 1
        out.append({"sym": m.group(2), "start": i + 1, "end": last + 1})
    return out


RB_CLASS_RE = re.compile(r"^(\s*)(?:class|module)\s+([\w:]+)")


def ranges_rb(lines):
    out, scopes = [], []
    for i, line in enumerate(lines):
        c = RB_CLASS_RE.match(line)
        if c:
            indent = len(c.group(1))
            while scopes and scopes[-1][0] >= indent:
                scopes.pop()
            scopes.append((indent, c.group(2).split("::")[-1]))
            continue
        m = RB_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        while scopes and scopes[-1][0] >= indent:
            scopes.pop()
        j = i + 1
        while j < len(lines) and lines[j].rstrip() != m.group(1) + "end":
            j += 1
        sym = (scopes[-1][1] + "." + m.group(2)) if scopes else m.group(2)
        out.append({"sym": sym, "start": i + 1, "end": min(j, len(lines) - 1) + 1})
    return out


RANGERS = {
    ".go": ranges_go, ".ts": ranges_js, ".tsx": ranges_js, ".js": ranges_js, ".jsx": ranges_js,
    ".graphqls": ranges_gql, ".graphql": ranges_gql, ".py": ranges_py, ".rb": ranges_rb, ".rake": ranges_rb,
}


def ranges_of_text(path, text):
    ext = os.path.splitext(path)[1].lower()
    fn = RANGERS.get(ext)
    return fn(text.split("\n")) if fn else []


def ranges_for(worktree, files):
    res = {}
    for p in files:
        try:
            text = git(worktree, "show", "HEAD:" + p)
        except subprocess.CalledProcessError:
            continue
        r = ranges_of_text(p, text)
        if r:
            res[p] = r
    return res


def changed_new_lines(diff):
    """ファイルごとの、新しい側で足された行の番号の集まり。"""
    out, cur, n = {}, None, 0
    for line in diff.split("\n"):
        m = re.match(r"^diff --git a/(.+?) b/", line)
        if m:
            cur = m.group(1)
            out[cur] = set()
            continue
        h = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
        if h:
            n = int(h.group(1))
            continue
        if cur is None or line.startswith(("---", "+++", "\\")):
            continue
        if line.startswith("+"):
            out[cur].add(n)
            n += 1
        elif line.startswith("-"):
            continue
        else:
            n += 1
    return out


def changed_functions(ranges, added):
    """差分に触られた関数を、新規か変更かをつけて返す。"""
    res = {}
    for path, rs in ranges.items():
        a = added.get(path, set())
        hit = []
        for r in rs:
            inside = [n for n in a if r["start"] <= n <= r["end"]]
            if not inside:
                continue
            kind = "new" if len(inside) >= r["end"] - r["start"] else "changed"
            hit.append({"sym": r["sym"], "kind": kind, "type": bool(r.get("type"))})
        if hit:
            res[path] = hit
    return res


# ---- 踏襲元 -----------------------------------------------------------------

def attach_precedents(worktree, meta, tracked):
    """meta の関数に precedent が書かれていれば、その関数のコードを git から取り出して足す。

    precedent は {"from": "元のファイルのパス。末尾が合えばよい", "name": "元の関数名"}。
    """
    def find(suffix):
        hit = [t for t in tracked if t == suffix] or [t for t in tracked if t.endswith(suffix)]
        return sorted(hit, key=len)[0] if hit else None

    for path, entry in (meta.get("fgraph") or {}).items():
        for fn in entry.get("funcs", []):
            pc = fn.get("precedent")
            if not pc or "text" in pc:
                continue
            src = find(pc.get("from", ""))
            if not src:
                print("踏襲元のファイルが見つからない:", pc)
                fn.pop("precedent")
                continue
            text = git(worktree, "show", "HEAD:" + src)
            hit = [r for r in ranges_of_text(src, text) if r["sym"] == pc["name"] or r["sym"].split(".")[-1] == pc["name"]]
            if not hit:
                print("踏襲元の関数が見つからない:", pc)
                fn.pop("precedent")
                continue
            r = hit[0]
            fn["precedent"] = {
                "path": src, "name": pc["name"], "start": r["start"], "end": r["end"],
                "text": "\n".join(text.split("\n")[r["start"] - 1:r["end"]]),
            }


# ---- 共通の頭を戻す ---------------------------------------------------------

def expander(paths, prefix):
    known = set(paths)

    def full(p):
        if not isinstance(p, str) or p in known:
            return p
        if prefix and (prefix + p) in known:
            return prefix + p
        hit = [k for k in known if k.endswith("/" + p)]
        return hit[0] if len(hit) == 1 else p
    return full


def expand_meta(meta, full):
    for g in meta.get("order", []):
        g["paths"] = [full(p) for p in g.get("paths", [])]
    fg = {}
    for p, e in (meta.get("fgraph") or {}).items():
        for fn in e.get("funcs", []):
            for k in ("usedBy", "uses"):
                for x in fn.get(k, []):
                    if "f" in x:
                        x["f"] = full(x["f"])
        fg[full(p)] = e
    if "fgraph" in meta:
        meta["fgraph"] = fg


def expand_graph(graph, full):
    for n in graph.get("nodes", []):
        if n.get("path"):
            n["path"] = full(n["path"])
        for a in n.get("attach", []) or []:
            if a.get("path"):
                a["path"] = full(a["path"])


# ---- コマンド ---------------------------------------------------------------

def cmd_scan(a):
    base = resolve_base(a.worktree, a.base)
    _, whole = collect(a.worktree, base)
    paths = files_of(whole)
    fns = changed_functions(ranges_for(a.worktree, paths), changed_new_lines(whole))
    for p in paths:
        print(p)
        for f in fns.get(p, []):
            print(f"    {f['kind']:7} {f['sym']}")


def cmd_init(a):
    base = resolve_base(a.worktree, a.base)
    commits, whole = collect(a.worktree, base)
    paths = files_of(whole)
    prefix = common_prefix(paths)
    os.makedirs(a.out_dir, exist_ok=True)
    short = [p[len(prefix):] if prefix and p.startswith(prefix) else p for p in paths]
    fns = changed_functions(ranges_for(a.worktree, paths), changed_new_lines(whole))
    print(f"基準 {base[:9]} / {len(commits)} コミット / {len(paths)} ファイル / 共通の頭 {prefix or '(なし)'}")
    for n, c in enumerate(commits, 1):
        print(f"[{n}] {c['sha'][:7]} {c['subject']}")
    print()
    for p, s in zip(paths, short):
        print("  " + s)
        for f in fns.get(p, []):
            print(f"      {f['kind']:7} {f['sym']}")
    fgraph = {}
    for p, s in zip(paths, short):
        funcs = [{"name": f["sym"].replace("executionContext.", ""), "sym": f["sym"], "kind": f["kind"], "note": "", "usedBy": [], "uses": []}
                 if not f.get("type") else
                 {"name": f["sym"], "sym": f["sym"], "kind": f["kind"], "isType": True, "note": "", "usedBy": [], "uses": []}
                 for f in fns.get(p, [])]
        fgraph[s] = {"note": "", "funcs": funcs}
    meta = {
        "title": "差分レビュー",
        "repo": "",
        "url": "",
        "summary": [],
        "focus": [],
        "order": [{"group": "未分類", "paths": short}],
        "fgraph": fgraph,
    }
    json.dump(meta, open(os.path.join(a.out_dir, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump({"layers": [], "nodes": [], "edges": []}, open(os.path.join(a.out_dir, "graph.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n雛形を {a.out_dir} に書いた。")


def sources_of(worktree, paths, diff):
    deleted = set(re.findall(r"^diff --git a/(.+?) b/.+\ndeleted file mode", diff, re.M))
    out = {}
    for path in paths:
        if path in deleted:
            continue
        try:
            text = git(worktree, "show", "HEAD:" + path)
        except Exception:
            continue
        if "\0" not in text:
            out[path] = text
    return out


def cmd_build(a):
    base = resolve_base(a.worktree, a.base)
    _, whole = collect(a.worktree, base)
    paths = files_of(whole)
    prefix = common_prefix(paths)
    full = expander(paths, prefix)
    meta = load(a.meta) or {}
    for path, entry in (meta.get("fgraph") or {}).items():
        funcs = entry.get("funcs") or []
        if len(funcs) >= 2 and not any(f.get("usedBy") or f.get("uses") for f in funcs):
            print("警告: %s は関数が %d 個あるが usedBy と uses が空。関数の図が縦一列になる。呼び出し元を grep で確かめて埋める" % (path, len(funcs)), file=sys.stderr)
    for key in ("summary", "focus"):
        if isinstance(meta.get(key), str):
            print("警告: meta.json の %s は文字列の配列で書く。文字列だったので 1 要素の配列として扱う" % key, file=sys.stderr)
            meta[key] = [meta[key]]
    graph = load(a.graph) or {}
    expand_meta(meta, full)
    expand_graph(graph, full)
    if meta.get("figureFile") and a.meta:
        fpath = os.path.join(os.path.dirname(os.path.abspath(a.meta)), meta["figureFile"])
        meta["figure"] = {"title": meta.get("figureTitle", "図解"), "html": open(fpath, encoding="utf-8").read()}
    tracked = git(a.worktree, "ls-files").split("\n")
    attach_precedents(a.worktree, meta, tracked)
    data = {
        "branch": git(a.worktree, "branch", "--show-current").strip(),
        "base": base,
        "head": git(a.worktree, "rev-parse", "HEAD").strip(),
        "prefix": prefix,
        "all": whole,
        "src": sources_of(a.worktree, paths, whole),
        "fnr": ranges_for(a.worktree, paths),
        "graph": graph,
        "meta": meta,
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = open(TEMPLATE, encoding="utf-8").read().replace("__DATA_JSON__", payload)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, "w", encoding="utf-8").write(html)
    print(len(paths), "files,", len(html), "bytes ->", a.out)


def added_lines(whole):
    """差分の追加行を、全体のパスごとの {新しい側の行番号: 行の本文} にする。"""
    out, path, n = {}, None, 0
    old_left = new_left = 0
    for line in whole.split("\n"):
        if old_left <= 0 and new_left <= 0:
            m = re.match(r"^\+\+\+ b/(.+)$", line)
            if m:
                path = m.group(1)
                continue
            m = re.match(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if m:
                old_left = int(m.group(1) or 1)
                n = int(m.group(2))
                new_left = int(m.group(3) or 1)
            continue
        if line.startswith("\\"):
            continue
        if line.startswith("+"):
            if path is not None:
                out.setdefault(path, {})[n] = line[1:]
            n += 1
            new_left -= 1
        elif line.startswith("-"):
            old_left -= 1
        else:
            n += 1
            old_left -= 1
            new_left -= 1
    return out


def unused_created(comments):
    used = {c.get("created") for c in comments}
    t = datetime.datetime.now(datetime.timezone.utc)
    while True:
        created = t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)
        if created not in used:
            return created
        t += datetime.timedelta(milliseconds=1)


def cmd_annotate(a):
    """findings.json の指摘を、差分の行に付くコメントとして comments.jsonc に足す。人のコメントは書き換えない。"""
    base = resolve_base(a.worktree, a.base)
    _, whole = collect(a.worktree, base)
    paths = files_of(whole)
    full = expander(paths, common_prefix(paths))
    added = added_lines(whole)
    findings = load(a.findings)
    folder = os.path.dirname(os.path.abspath(a.comments))
    lock = open(os.path.join(folder, ".cm.lock"), "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        try:
            with open(a.comments, encoding="utf-8") as fh:
                body = fh.read()
        except FileNotFoundError:
            body = ""
        data = json.loads(body) if body.strip() else {"comments": []}
        n_ok = skipped = 0
        for f in findings:
            path = full(f["path"])
            rows = added.get(path, {})
            line = int(f["line"])
            if line not in rows:
                print("警告: %s:%d は差分の追加行ではないため、行に付かない。スキップ" % (f["path"], line), file=sys.stderr)
                skipped += 1
                continue
            quote = "全体 %s:%d %s" % (path, line, rows[line].strip()[:50])
            text = "【レビュー】" + f["text"].strip()
            if any(c.get("quote") == quote and c.get("text") == text for c in data["comments"]):
                continue
            data["comments"].append({"file": os.path.basename(a.html), "quote": quote, "text": text, "status": "done", "created": unused_created(data["comments"])})
            n_ok += 1
        tmp = a.comments + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, a.comments)
    finally:
        lock.close()
    print("%d 件のコメントを %s に足した" % (n_ok, a.comments))
    if skipped:
        sys.exit("%d 件の指摘は差分の追加行に当たらず、付けられなかった" % skipped)


p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="cmd", required=True)
ann = sub.add_parser("annotate")
ann.add_argument("--worktree", required=True)
ann.add_argument("--base")
ann.add_argument("--findings", required=True)
ann.add_argument("--html", required=True, help="コメントを付ける HTML のファイル名")
ann.add_argument("--comments", required=True, help="作業ディレクトリの comments.jsonc")
for name in ("init", "build", "scan"):
    s = sub.add_parser(name)
    s.add_argument("--worktree", required=True)
    s.add_argument("--base")
    if name == "init":
        s.add_argument("--out-dir", required=True)
    elif name == "build":
        s.add_argument("--out", required=True)
        s.add_argument("--notes", help="使わない。古い呼び出しとの互換のためだけに受け付ける")
        s.add_argument("--graph")
        s.add_argument("--meta")
a = p.parse_args()
{"init": cmd_init, "build": cmd_build, "scan": cmd_scan, "annotate": cmd_annotate}[a.cmd](a)
