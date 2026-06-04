"""导出（plan §8）。

md / html / docx 三种格式。默认 bilingual（句级并排，复用 translate 的编号对齐），
每个 chunk 开头标一个时间锚点作章节标记；--zh-only 输出纯中文。
"""
from __future__ import annotations

import html as _html

from translate import Sentence


def _fmt_time(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def export(sentences: list[Sentence], out_base: str, *,
           formats: tuple[str, ...] = ("md",),
           bilingual: bool = True, zh_only: bool = False) -> list[str]:
    writers = {"md": _export_md, "html": _export_html, "docx": _export_docx}
    paths = []
    for fmt in formats:
        writer = writers.get(fmt)
        if writer:
            paths.append(writer(sentences, f"{out_base}.{fmt}", bilingual, zh_only))
    return paths


def _export_md(sentences: list[Sentence], path: str,
               bilingual: bool, zh_only: bool) -> str:
    lines = ["# 转写翻译结果", ""]
    for s in sentences:
        if s.time_anchor is not None:
            lines += ["", f"## [{_fmt_time(s.time_anchor)}]", ""]
        if zh_only:
            lines.append(s.zh)
        elif bilingual:
            lines += [f"**EN** {s.en}", f"**中** {s.zh}", ""]
        else:
            lines.append(s.zh)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def _export_html(sentences: list[Sentence], path: str,
                 bilingual: bool, zh_only: bool) -> str:
    body = []
    for s in sentences:
        if s.time_anchor is not None:
            body.append(f'<h2 class="anchor">[{_fmt_time(s.time_anchor)}]</h2>')
        en, zh = _html.escape(s.en), _html.escape(s.zh)
        if zh_only:
            body.append(f"<p>{zh}</p>")
        elif bilingual:
            body.append(
                f'<p class="pair"><span class="en">{en}</span><br>'
                f'<span class="zh">{zh}</span></p>'
            )
        else:
            body.append(f"<p>{zh}</p>")
    doc = (
        '<!doctype html>\n<html lang="zh"><head><meta charset="utf-8">\n'
        "<title>转写翻译结果</title>\n<style>\n"
        "body{font-family:-apple-system,system-ui,sans-serif;max-width:800px;"
        "margin:2rem auto;padding:0 1rem;line-height:1.7}\n"
        ".anchor{color:#888;font-size:.9rem;border-top:1px solid #eee;padding-top:1rem}\n"
        ".en{color:#555}.zh{color:#111}.pair{margin:.6rem 0}\n"
        "</style></head><body>\n<h1>转写翻译结果</h1>\n"
        + "\n".join(body)
        + "\n</body></html>\n"
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def _export_docx(sentences: list[Sentence], path: str,
                 bilingual: bool, zh_only: bool) -> str:
    from docx import Document

    doc = Document()
    doc.add_heading("转写翻译结果", level=0)
    for s in sentences:
        if s.time_anchor is not None:
            doc.add_heading(f"[{_fmt_time(s.time_anchor)}]", level=2)
        if zh_only:
            doc.add_paragraph(s.zh)
        elif bilingual:
            doc.add_paragraph().add_run(s.en).italic = True
            doc.add_paragraph(s.zh)
        else:
            doc.add_paragraph(s.zh)
    doc.save(path)
    return path
