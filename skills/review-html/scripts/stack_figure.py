#!/usr/bin/env python3
"""積み重ねた PR の、全体の中のこの PR の位置を示す図解の断片を書き、meta.json に figureFile と figureTitle を足す。

  stack_figure.py --stack stack.json --current PR5 --meta meta.json [--out stack.html]

stack.json の形:
  {
    "overview": "全体では、〜を作っています。",
    "steps": [{"title": "選ぶ", "desc": "説明", "prs": ["PR4", "PR5"]}],
    "stack": [{"name": "PR4", "number": "#6962", "desc": "土台のテーブル"}]
  }
stack は、土台から順に並べる。--current に、stack の name のどれかを渡す。
"""
import argparse
import html
import json
import os
import sys

ACCENT = "var(--accent)"


def esc(text):
    return html.escape(str(text), quote=True)


def box_style(on):
    border = "2px solid " + ACCENT if on else "1px solid var(--line)"
    return "border:%s;background:%s" % (border, "var(--hunk-bg)" if on else "var(--surface)")


def fragment(spec, current):
    out = ['<div style="font-size:13px;line-height:1.6;color:var(--fg)">']
    if spec.get("overview"):
        out.append('<div style="margin-bottom:10px">%s</div>' % esc(spec["overview"]))
    steps = spec.get("steps") or []
    if steps:
        out.append('<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">')
        for i, step in enumerate(steps):
            on = current in step.get("prs", [])
            out.append(
                '<div style="flex:1;min-width:150px;%s;border-radius:8px;padding:8px 10px">'
                '<div style="font-weight:700;color:%s">%d. %s</div>'
                '<div style="font-size:12px;color:var(--muted);white-space:pre-line">%s</div>'
                '<div style="font-size:11.5px;margin-top:4px;color:var(--muted)">%s</div></div>'
                % (box_style(on), ACCENT if on else "var(--fg)", i + 1, esc(step["title"]), esc(step.get("desc", "")), esc(" / ".join(step.get("prs", []))))
            )
            if i < len(steps) - 1:
                out.append('<div style="align-self:center;color:var(--muted)">→</div>')
        out.append("</div>")
    out.append('<div style="font-weight:700;margin-bottom:4px">PR の積み重ね</div>')
    out.append('<div style="display:flex;flex-direction:column;gap:3px">')
    for pr in spec["stack"]:
        on = pr["name"] == current
        mark = '<span style="color:%s;font-weight:700;margin-left:8px">← この PR</span>' % ACCENT if on else ""
        out.append(
            '<div style="%s;border-radius:6px;padding:4px 10px;display:flex;gap:10px;align-items:baseline">'
            '<span style="font-family:var(--mono);font-size:12px;min-width:54px;font-weight:600;color:%s">%s</span>'
            '<span style="font-family:var(--mono);font-size:11.5px;color:var(--muted);min-width:48px">%s</span>'
            "<span>%s%s</span></div>"
            % (box_style(on), ACCENT if on else "var(--muted)", esc(pr["name"]), esc(pr.get("number", "")), esc(pr.get("desc", "")), mark)
        )
    out.append("</div></div>")
    return "".join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stack", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--meta", required=True)
    p.add_argument("--out", default="stack.html", help="meta.json からの相対パス")
    p.add_argument("--title", default="全体の中の、この PR の位置")
    a = p.parse_args()
    with open(a.stack, encoding="utf-8") as fh:
        spec = json.load(fh)
    if a.current not in [pr["name"] for pr in spec.get("stack", [])]:
        sys.exit("--current が stack の name にありません: " + a.current)
    folder = os.path.dirname(os.path.abspath(a.meta))
    with open(os.path.join(folder, a.out), "w", encoding="utf-8") as fh:
        fh.write(fragment(spec, a.current))
    with open(a.meta, encoding="utf-8") as fh:
        meta = json.load(fh)
    meta["figureFile"], meta["figureTitle"] = a.out, a.title
    with open(a.meta, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("図解を %s に書き、meta.json に足した" % a.out)


main()
