#!/usr/bin/env python3
"""md_to_mindmap.py — Level 3 executable.
Parse Markdown / indented outline / arrow-flow into a node tree,
export XMind(.xmind), FreeMind(.mm), OPML(.opml). Zero-LLM, runs once and emits files.

Usage:
  python3 md_to_mindmap.py --input TEXT --outdir DIR [--root-title NAME]
"""
import argparse, json, re, zipfile, uuid, os
from xml.sax.saxutils import escape as _x

# ---------- parse ----------
def _nid(): return uuid.uuid4().hex[:16]

def parse(text):
    """Return root node dict {title, children, note}. Auto-detect Markdown / outline / arrow."""
    lines = [l for l in text.splitlines()]
    # Markdown headings present?
    if any(re.match(r'\s*#{1,6}\s+\S', l) for l in lines):
        return _parse_md(lines)
    # arrow-flow dominant?
    if sum('→' in l or '->' in l for l in lines) >= sum(1 for l in lines if l.strip())*0.4:
        return _parse_arrow(lines)
    return _parse_indent(lines)

def _parse_md(lines):
    root = {"title": "", "children": [], "note": []}
    stack = [(-1, root)]            # (level, node)
    for raw in lines:
        m = re.match(r'\s*(#{1,6})\s+(.*)', raw)
        if m:
            lvl = len(m.group(1))
            node = {"title": m.group(2).strip(), "children": [], "note": []}
            if lvl == 1 and not root["title"]:
                root["title"] = node["title"]
                stack = [(0, root)]
                continue
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            (stack[-1][1])["children"].append(node)
            stack.append((lvl, node))
        else:
            t = raw.strip()
            if not t: continue
            if t.startswith(('-', '*', '+')):
                (stack[-1][1])["children"].append(
                    {"title": t.lstrip('-*+ ').strip(), "children": [], "note": []})
            else:
                (stack[-1][1]).setdefault("note", []).append(t)
    if not root["title"]:
        root["title"] = "思维导图"
    return root

def _parse_indent(lines):
    root = {"title": "", "children": [], "note": []}
    stack = [(-1, root)]
    for raw in lines:
        if not raw.strip(): continue
        if re.match(r'^\s*(┌|┐|└|├|│)', raw):
            indent = 0
        else:
            indent = len(raw) - len(raw.lstrip())
        title = re.sub(r'^[\s│├└─┌┐]+', '', raw).strip()
        note = ""
        if '←' in title:
            title, note = [s.strip() for s in title.split('←', 1)]
        node = {"title": title, "children": [], "note": [note] if note else []}
        if indent == 0 and not root["title"]:
            root["title"] = title; stack = [(0, root)]; continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        (stack[-1][1])["children"].append(node)
        stack.append((indent, node))
    if not root["title"]: root["title"] = "思维导图"
    return root

def _parse_arrow(lines):
    root = {"title": "", "children": [], "note": []}
    for raw in lines:
        if not raw.strip(): continue
        parts = re.split(r'\s*(?:→|->)\s*', raw.strip())
        cur = root
        for p in parts:
            node = {"title": p.strip(), "children": [], "note": []}
            cur["children"].append(node); cur = node
    if not root["title"]:
        if root["children"]: root["title"] = root["children"][0]["title"]
        else: root["title"] = "思维导图"
    return root

# ---------- export ----------
def to_xmind(root, path, sheet_title="Sheet 1"):
    def topic(n):
        d = {"id": _nid(), "title": n["title"]}
        note = " ".join(n.get("note", [])).strip()
        if note: d["notes"] = {"plain": {"content": note}}
        if n["children"]:
            d["children"] = {"attached": [topic(c) for c in n["children"]]}
        return d
    content = [{"id": _nid(), "class": "sheet", "title": sheet_title, "rootTopic": topic(root)}]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("content.json", json.dumps(content, ensure_ascii=False))
        z.writestr("metadata.json", json.dumps({"creator": {"name": "md-to-mindmap", "version": "1.0"}}))
        z.writestr("manifest.json", json.dumps({"file-entries": {"content.json": {}, "metadata.json": {}}}))

def _mm_node(n):
    note = " ".join(n.get("note", [])).strip()
    rich = f'<richcontent TYPE="NOTE"><html><body><p>{_x(note)}</p></body></html></richcontent>' if note else ""
    inner = "".join(_mm_node(c) for c in n["children"])
    return f'<node TEXT="{_x(n["title"])}">{rich}{inner}</node>'

def to_mm(root, path):
    xml = ('<map version="1.0.1"><node TEXT="' + _x(root["title"]) + '">'
           + " ".join(_mm_node(c) for c in root["children"]) + "</node></map>")
    open(path, "w", encoding="utf-8").write(xml)

def _ol(n):
    note = " ".join(n.get("note", [])).strip()
    extra = f' _note="{_x(note)}"' if note else ""
    inner = "".join(_ol(c) for c in n["children"])
    return f'<outline text="{_x(n["title"])}"{extra}>{inner}</outline>'

def to_opml(root, path):
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<opml version="2.0"><head><title>' + _x(root["title"]) + '</title></head><body>'
           + _ol(root) + "</body></opml>")
    open(path, "w", encoding="utf-8").write(xml)

def count(n): return 1 + sum(count(c) for c in n["children"])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--root-title", default=None)
    ap.add_argument("--formats", default="xmind,mm,opml")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    raw = open(a.input, encoding="utf-8").read() if os.path.exists(a.input) else a.input
    root = parse(raw)
    if a.root_title: root["title"] = a.root_title
    base = os.path.splitext(os.path.basename(a.input))[0] if os.path.exists(a.input) else "mindmap"
    made = []
    if "xmind" in a.formats:
        p = os.path.join(a.outdir, base + ".xmind"); to_xmind(root, p); made.append(p)
    if "mm" in a.formats:
        p = os.path.join(a.outdir, base + ".mm"); to_mm(root, p); made.append(p)
    if "opml" in a.formats:
        p = os.path.join(a.outdir, base + ".opml"); to_opml(root, p); made.append(p)
    print("root:", root["title"], "| nodes:", count(root))
    for m in made: print("WROTE", m)

if __name__ == "__main__":
    main()
