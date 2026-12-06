import { imageNodes } from "./images.js";
import { el } from "./dom.js";

const URL_PATTERN = /https?:\/\/[A-Za-z0-9\-._~:\/?#\[\]@!$&'()*+,;=%]+/g;
const count = (text, ch) => text.split(ch).length - 1;

function trimUrl(url) {
  while (/[.,;:!?'\]]$/.test(url) || (url.endsWith(")") && count(url, ")") > count(url, "("))) url = url.slice(0, -1);
  return url;
}

function linkUrls(text) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(URL_PATTERN)) {
    const url = trimUrl(match[0]);
    if (match.index > last) nodes.push(text.slice(last, match.index));
    nodes.push(Object.assign(document.createElement("a"), { href: url, textContent: url, target: "_blank", rel: "noopener noreferrer" }));
    last = match.index + url.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

export function linkify(text) {
  return imageNodes(text, { onText: linkUrls });
}

function mdInline(text) {
  const nodes = [];
  let last = 0;
  const pattern = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/g;
  for (const m of text.matchAll(pattern)) {
    if (m.index > last) nodes.push(...linkify(text.slice(last, m.index)));
    if (m[1]) nodes.push(el("code", { textContent: m[1].slice(1, -1) }));
    else if (m[2]) nodes.push(el("strong", {}, mdInline(m[2].slice(2, -2))));
    else nodes.push(Object.assign(document.createElement("a"), { href: m[4], textContent: m[3], target: "_blank", rel: "noopener noreferrer" }));
    last = m.index + m[0].length;
  }
  if (last < text.length) nodes.push(...linkify(text.slice(last)));
  return nodes;
}

function mdCells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

export function renderMarkdown(text) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;
  const isBlockStart = (l) => /^(```|#{1,6}\s|>\s?|\s*([-*]|\d+\.)\s|-{3,}\s*$|\|)/.test(l);
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = /^```(.*)$/.exec(line);
    if (fence) {
      const body = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) body.push(lines[i++]);
      i++;
      out.push(el("pre", {}, [el("code", { textContent: body.join("\n") })]));
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) { out.push(el(`h${heading[1].length}`, {}, mdInline(heading[2]))); i++; continue; }
    if (/^-{3,}\s*$/.test(line)) { out.push(el("hr")); i++; continue; }
    if (/^\|/.test(line) && i + 1 < lines.length && /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[i + 1])) {
      const head = mdCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\|/.test(lines[i])) rows.push(mdCells(lines[i++]));
      out.push(el("table", {}, [
        el("thead", {}, [el("tr", {}, head.map((c) => el("th", {}, mdInline(c))))]),
        el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, mdInline(c)))))),
      ]));
      continue;
    }
    if (/^>\s?/.test(line)) {
      const body = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) body.push(lines[i++].replace(/^>\s?/, ""));
      out.push(el("blockquote", {}, renderMarkdown(body.join("\n"))));
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s/.test(line)) {
      const root = { indent: -1, node: null, children: [] };
      const stack = [root];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s/.test(lines[i])) {
        const m = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(lines[i]);
        const indent = m[1].length;
        const ordered = /\d/.test(m[2]);
        while (stack.length > 1 && stack[stack.length - 1].indent >= indent) stack.pop();
        const parent = stack[stack.length - 1];
        const li = el("li", {}, mdInline(m[3]));
        let list = parent.lastList;
        if (!list || list.ordered !== ordered) {
          list = { ordered, node: el(ordered ? "ol" : "ul"), indent };
          parent.lastList = list;
          if (parent === root) out.push(list.node);
          else parent.li.append(list.node);
        }
        list.node.append(li);
        stack.push({ indent, li, lastList: null });
        i++;
      }
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && (para.length === 0 || !isBlockStart(lines[i]))) para.push(lines[i++]);
    const nodes = [];
    para.forEach((l, k) => {
      if (k) nodes.push(el("br"));
      nodes.push(...mdInline(l));
    });
    out.push(el("p", {}, nodes));
  }
  return out;
}
