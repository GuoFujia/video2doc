"""Markdown, local HTML and optional editable Word export."""
from html import escape
from pathlib import Path
import json
import re
from markdown_it import MarkdownIt


def block_markdown(b):
    if b.kind in {"image", "video"}:
        alt = (b.caption or "图片").replace("[", "(").replace("]", ")").replace("\n", " ")
        label = "原文中的视频截图（尚未进行多帧分析）" if b.kind == "video" else "图片"
        return f"![{alt}]({b.asset})\n\n*{label}：{alt}*"
    if b.kind == "heading":
        return "#" * b.level + " " + b.text.lstrip("# ")
    if b.kind == "code":
        fence = "`" * max(3, max((len(x) + 1 for x in re.findall(r'`+', b.text)), default=3))
        return fence + "\n" + b.text + "\n" + fence
    return b.text


def markdown_parser():
    return MarkdownIt("commonmark", {"html": False, "breaks": True}).enable("table")


def export_document(output, blocks, metadata, docx=False):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    md = "\n\n".join(block_markdown(b) for b in blocks) + "\n"
    warnings = []
    if metadata.get("errors"):
        warnings.append("解析遇到错误，此文档仅包含已完成部分。")
    if metadata.get("frame_limit_reached"):
        warnings.append("达到抽帧上限，文档可能不完整。")
    if warnings:
        md = "> " + " ".join(warnings) + "\n\n" + md
    (output / "document.md").write_text(md, encoding="utf-8")
    parser = markdown_parser()
    # Only locally generated media are embedded. Source OCR cannot inject remote images.
    def image_rule(tokens, idx, options, env):
        token = tokens[idx]
        src = token.attrGet("src") or ""
        if not re.fullmatch(r"assets/[a-z]+_[a-f0-9]+\.png", src):
            return escape(token.content)
        return f'<img src="{escape(src, quote=True)}" alt="{escape(token.content, quote=True)}" loading="lazy">'
    parser.renderer.rules["image"] = image_rule
    page = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; style-src 'unsafe-inline'">
<title>video2doc</title><style>
body{font:17px/1.85 system-ui,sans-serif;max-width:920px;margin:48px auto;padding:0 24px;color:#20252a}
h1,h2,h3,h4{line-height:1.4;margin-top:1.6em}p{overflow-wrap:anywhere}
img{max-width:100%;height:auto}pre{overflow:auto;padding:16px;background:#f4f5f6;border-radius:6px}
table{border-collapse:collapse;display:block;overflow:auto}td,th{border:1px solid #ccd2d8;padding:8px 12px}
blockquote{border-left:4px solid #cbd5e1;margin-left:0;padding-left:16px;color:#596579}
@media print{body{margin:0;max-width:none}pre,table{overflow:visible}}
</style></head><body>''' + parser.render(md) + "</body></html>"
    (output / "document.html").write_text(page, encoding="utf-8")
    metadata = dict(metadata, blocks=[b.to_dict() for b in blocks])
    (output / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    if docx:
        export_word(output, blocks, warnings)


def export_word(output, blocks, warnings):
    from docx import Document
    from docx.shared import Inches
    document = Document()
    for warning in warnings:
        document.add_paragraph(warning)
    for b in blocks:
        if b.kind == "heading":
            document.add_heading(b.text.lstrip("# "), level=b.level)
        elif b.kind in {"image", "video"}:
            path = output / b.asset
            if path.is_file():
                document.add_picture(str(path), width=Inches(6))
            document.add_paragraph(("原文中的视频（仅截图）：" if b.kind == "video" else "图片：") + b.caption)
        elif b.kind == "table":
            tokens = markdown_parser().parse(b.text)
            rows, row = [], []
            for token in tokens:
                if token.type == "tr_open":
                    row = []
                elif token.type == "inline":
                    row.append(token.content)
                elif token.type == "tr_close":
                    rows.append(row)
            if rows:
                table = document.add_table(rows=0, cols=max(map(len, rows)))
                table.style = "Table Grid"
                for row in rows:
                    cells = table.add_row().cells
                    for i, value in enumerate(row):
                        cells[i].text = value
            else:
                document.add_paragraph(b.text)
        elif b.kind == "list":
            for line in b.text.splitlines():
                ordered = bool(re.match(r"\s*\d+[.)]\s", line))
                document.add_paragraph(re.sub(r"^\s*(?:[-*+] |\d+[.)]\s+)", "", line), style="List Number" if ordered else "List Bullet")
        else:
            document.add_paragraph(b.text)
    document.save(str(output / "document.docx"))
