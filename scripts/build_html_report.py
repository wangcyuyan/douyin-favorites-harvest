# -*- coding: utf-8 -*-
"""暗色主题单文件 HTML 阅读版生成器。

用法:
    python build_html_report.py --src ./out [--title "我的抖音收藏分析"] [--summary 分析总结.md]

扫描 --src 下 NN_*/transcript_plain.txt（含 配图/ 与 配图OCR.txt），图片 base64
内嵌成单文件 HTML，浏览器直接打开。
"""
import argparse
import base64
import glob
import html
import json
import os
import re

CSS = """
:root{--bg:#0d1117;--panel:#161b22;--border:#30363d;--fg:#e6edf3;
--muted:#8b949e;--accent:#58a6ff;--gold:#d29922}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font-family:'Segoe UI','Microsoft YaHei',sans-serif;line-height:1.8}
.layout{display:flex;max-width:1200px;margin:0 auto;min-height:100vh}
nav{width:300px;flex-shrink:0;background:var(--panel);border-right:1px solid var(--border);
padding:24px 16px;position:sticky;top:0;height:100vh;overflow-y:auto}
nav h1{font-size:16px;margin:0 0 16px;color:var(--accent)}
nav a{display:block;color:var(--fg);text-decoration:none;padding:8px 10px;
border-radius:6px;font-size:13px;margin-bottom:4px;border:1px solid transparent}
nav a:hover{background:#21262d;border-color:var(--border)}
main{flex:1;padding:32px 40px;max-width:840px}
article{background:var(--panel);border:1px solid var(--border);border-radius:10px;
padding:28px 32px;margin-bottom:28px}
article h2{margin:0 0 4px;font-size:19px}
.meta{color:var(--muted);font-size:12px;margin-bottom:18px}
pre{white-space:pre-wrap;word-break:break-word;font-family:inherit;font-size:14.5px;
margin:0;color:var(--fg)}
img.fit{max-width:100%;border-radius:8px;margin:8px 0;border:1px solid var(--border)}
.ocr{background:#0a0e14;border:1px dashed var(--border);border-radius:8px;
padding:12px 16px;margin-top:12px;color:var(--muted);font-size:13px;white-space:pre-wrap}
details{margin-top:14px}summary{cursor:pointer;color:var(--accent);font-size:13px}
.tier{display:inline-block;font-size:12px;padding:2px 10px;border-radius:99px;
border:1px solid var(--gold);color:var(--gold);margin-left:8px}
@media(max-width:900px){nav{display:none}}
"""


def load_items(src):
    items = []
    for d in sorted(glob.glob(os.path.join(src, "[0-9][0-9]_*"))):
        tp = os.path.join(d, "transcript_plain.txt")
        if not os.path.exists(tp):
            continue
        text = open(tp, encoding="utf-8").read().strip()
        vid = os.path.basename(d).split("_", 1)[-1]
        title = text.split("\n")[0][:40] if text else vid
        # 配图
        imgs = []
        for ip in sorted(glob.glob(os.path.join(d, "配图", "*.jpg"))
                         + glob.glob(os.path.join(d, "配图", "*.webp"))
                         + glob.glob(os.path.join(d, "配图", "*.png"))):
            ext = os.path.splitext(ip)[1].lstrip(".").lower()
            mime = "jpeg" if ext == "jpg" else ext
            with open(ip, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            imgs.append(f"data:image/{mime};base64,{b64}")
        # 分级标注（文件名或文本中的标记）
        tier = ""
        m = re.search(r"【(🌟+|重要|一般重要|娱乐|个人向)】", text[:120])
        if m:
            tier = m.group(1)
        ocr_p = os.path.join(d, "配图OCR.txt")
        ocr = open(ocr_p, encoding="utf-8").read() if os.path.exists(ocr_p) else ""
        items.append({"dir": d, "id": vid, "title": title, "text": text,
                      "imgs": imgs, "ocr": ocr, "tier": tier})
    return items


def build(src, title, summary_md):
    items = load_items(src)
    nav = "".join(
        f'<a href="#a{i}">{i+1}. {html.escape(it["title"])}</a>'
        for i, it in enumerate(items))
    arts = []
    for i, it in enumerate(items):
        ocr_html = (f'<details><summary>配图 OCR 文字</summary>'
                    f'<div class="ocr">{html.escape(it["ocr"])}</div></details>'
                    if it["ocr"] else "")
        imgs_html = "".join(f'<img class="fit" src="{src}" loading="lazy">'
                            for src in it["imgs"])
        tier_html = f'<span class="tier">{it["tier"]}</span>' if it["tier"] else ""
        arts.append(f"""<article id="a{i}">
<h2>{i+1}. {html.escape(it['title'])}{tier_html}</h2>
<div class="meta">id: {it['id']} · 正文 {len(it['text'])} 字 · 配图 {len(it['imgs'])} 张</div>
<pre>{html.escape(it['text'])}</pre>
{imgs_html}{ocr_html}
</article>""")
    summary_html = ""
    if summary_md and os.path.exists(summary_md):
        smd = html.escape(open(summary_md, encoding="utf-8").read())
        summary_html = f"""<article id="summary">
<h2>📌 分析总结</h2><pre>{smd}</pre></article>"""
    doc = f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{CSS}</style></head>
<body><div class="layout">
<nav><h1>{html.escape(title)}</h1>{nav}</nav>
<main>{summary_html}{''.join(arts)}</main>
</div></body></html>"""
    return doc, len(items)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--title", default="抖音收藏阅读版")
    ap.add_argument("--summary", default=None, help="分析总结.md 路径")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out = args.out or os.path.join(args.src, "阅读版.html")
    doc, n = build(args.src, args.title, args.summary)
    with open(out, "w", encoding="utf-8") as f:
        f.write(doc)
    size = os.path.getsize(out)
    log_text = f"✅ {n} 篇 → {out}（{size/1e6:.1f} MB）"
    print(log_text)


if __name__ == "__main__":
    main()
