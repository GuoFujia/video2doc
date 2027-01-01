"""Export human-readable Markdown, safe standalone HTML and metadata."""
from html import escape
from pathlib import Path
import json


def export_document(output, blocks, metadata):
    output = Path(output)
    md, html = [], []
    for b in blocks:
        if b.kind in {"image", "video"}:
            alt = (b.caption or ("视频截图" if b.kind == "video" else "图片")).replace("[", "(").replace("]", ")").replace("\n", " ")
            label = f"视频截图 · {b.timestamp:.1f}s" if b.kind == "video" else "图片"
            md.append(f"![{alt}]({b.asset})\n\n*{label}：{alt}*")
            html.append(f'<figure><img src="{escape(b.asset, quote=True)}" alt="{escape(alt, quote=True)}"><figcaption>{escape(label)}：{escape(alt)}</figcaption></figure>')
        elif b.kind == "heading":
            md.append("## " + b.text.lstrip("# "))
            html.append(f"<h2>{escape(b.text.lstrip('# '))}</h2>")
        elif b.kind == "code":
            md.append("````\n" + b.text + "\n````")
            html.append(f"<pre><code>{escape(b.text)}</code></pre>")
        else:
            md.append(b.text)
            tag = "pre" if b.kind in {"table", "list"} else "p"
            html.append(f"<{tag}>{escape(b.text)}</{tag}>")
    (output / "document.md").write_text("\n\n".join(md) + "\n", encoding="utf-8")
    # All OCR content is HTML-escaped, no active scripts or remote assets.
    page = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>video2doc</title><style>
body{font:16px/1.8 system-ui,sans-serif;max-width:850px;margin:48px auto;padding:0 20px;color:#20252a}
h2{line-height:1.4;margin-top:1.5em}p,pre{white-space:pre-wrap;overflow-wrap:anywhere}
figure{margin:1.5em 0}img{max-width:100%;height:auto}figcaption{font-size:.9em;color:#67717d}
pre{padding:12px;background:#f4f5f6;border-radius:6px}
</style></head><body>""" + "\n".join(html) + "</body></html>"
    (output / "document.html").write_text(page, encoding="utf-8")
    metadata = dict(metadata, blocks=[b.to_dict() for b in blocks])
    (output / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
