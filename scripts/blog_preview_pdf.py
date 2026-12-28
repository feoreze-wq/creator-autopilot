"""06_publish/blog_post.md를 네이버 블로그/티스토리 미리보기 HTML 및 PDF로 변환한다 (stdlib + 로컬 Chrome headless)."""

from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import re
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.config import PROJECT_ROOT, ensure_within_workspace, get_run_dir

IMAGE_COMMENT_RE = re.compile(r"^<!--\s*(?:\[이미지\s*\d+\]\s*)?([^:]+):\s*(runs/[^\s>]+\.(?:png|jpe?g|webp))[^>]*-->$", re.IGNORECASE)
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`]+)`")
ORDERED_RE = re.compile(r"^\d+\.\s+(.*)$")


def _inline_format(text: str) -> str:
    escaped = html.escape(text)
    escaped = LINK_RE.sub(r'<a href="\2" target="_blank" rel="noopener">\1</a>', escaped)
    escaped = BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = ITALIC_RE.sub(r"<em>\1</em>", escaped)
    escaped = INLINE_CODE_RE.sub(r"<code>\1</code>", escaped)
    return escaped


def _find_chrome_binary() -> str:
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    raise RuntimeError("PDF 변환용 Chrome/Chromium 실행 파일을 찾을 수 없습니다.")


def _resolve_image_uri(rel_path: str) -> tuple[str | None, str]:
    """로컬 이미지를 data:<mime>;base64,... URI로 인코딩해 단일 HTML 이식성을 보장한다."""
    try:
        abs_path = ensure_within_workspace(PROJECT_ROOT / rel_path)
    except ValueError:
        return (None, rel_path)
    if not abs_path.is_file():
        return (None, rel_path)
    mime = mimetypes.guess_type(abs_path.name)[0] or "image/png"
    b64 = base64.b64encode(abs_path.read_bytes()).decode("ascii")
    return (f"data:{mime};base64,{b64}", rel_path)


def _build_geo_json_ld(markdown_text: str) -> str:
    """AI 검색(GEO)·티스토리/워드프레스용 Article + FAQPage JSON-LD 스크립트를 생성한다."""
    title = ""
    faqs: list[dict[str, object]] = []
    lines = markdown_text.splitlines()
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not title and stripped.startswith("# "):
            title = stripped[2:].strip()
        if re.match(r"^\*\*Q\d+\..*\*\*$", stripped):
            question = stripped.strip("*").strip()
            answer = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            if answer:
                faqs.append(
                    {
                        "@type": "Question",
                        "name": question,
                        "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"\*\*", "", answer)},
                    }
                )
    graph: list[dict[str, object]] = [{"@type": "Article", "headline": title or "블로그 포스트", "inLanguage": "ko-KR"}]
    if faqs:
        graph.append({"@type": "FAQPage", "mainEntity": faqs})
    payload = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
    return f'<script type="application/ld+json">{payload}</script>'


def render_blog_preview_html(markdown_text: str, *, meta_badge: str = "블로그 발행 미리보기") -> str:
    """마크다운과 이미지 첨부 마커(<!-- [이미지 N] ...: runs/...png -->)를 인쇄용 HTML로 렌더링한다."""
    lines = markdown_text.splitlines()
    out: list[str] = []
    i = 0
    title_emitted = False

    while i < len(lines):
        raw = lines[i].strip()
        if not raw:
            i += 1
            continue

        img_match = IMAGE_COMMENT_RE.match(raw)
        if img_match:
            caption = img_match.group(1).strip()
            rel_path = img_match.group(2).strip()
            uri, _ = _resolve_image_uri(rel_path)
            if uri:
                out.append(
                    f'<figure class="post-image">'
                    f'<img src="{html.escape(uri)}" alt="{html.escape(caption)}" />'
                    f'<figcaption>{html.escape(caption)}</figcaption>'
                    f'</figure>'
                )
            else:
                out.append(f'<div class="missing-image">[이미지 누락] {html.escape(rel_path)}</div>')
            i += 1
            continue

        if raw.startswith("<!--"):
            i += 1
            continue

        if raw.startswith("# ") and not title_emitted:
            title_emitted = True
            out.append(f'<div class="meta-badge">{html.escape(meta_badge)}</div>')
            out.append(f'<h1>{_inline_format(raw[2:].strip())}</h1>')
            out.append('<hr class="title-rule" />')
            i += 1
            continue

        if raw.startswith("## "):
            out.append(f'<h2>{_inline_format(raw[3:].strip())}</h2>')
            i += 1
            continue

        if raw.startswith("### "):
            out.append(f'<h3>{_inline_format(raw[4:].strip())}</h3>')
            i += 1
            continue

        if raw == "---":
            out.append('<hr class="section-rule" />')
            i += 1
            continue

        if raw.startswith("> "):
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("> "):
                quote_lines.append(_inline_format(lines[i].strip()[2:].strip()))
                i += 1
            out.append(f'<blockquote>{"<br />".join(quote_lines)}</blockquote>')
            continue

        if raw.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|"):
            header_cells = [c.strip() for c in raw.strip("|").split("|")]
            i += 2  # skip header + separator
            rows_html: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows_html.append("<tr>" + "".join(f"<td>{_inline_format(c)}</td>" for c in cells) + "</tr>")
                i += 1
            thead = "<thead><tr>" + "".join(f"<th>{_inline_format(c)}</th>" for c in header_cells) + "</tr></thead>"
            out.append(f'<table class="info-table">{thead}<tbody>{"".join(rows_html)}</tbody></table>')
            continue

        if raw.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(f"<li>{_inline_format(lines[i].strip()[2:].strip())}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        ord_match = ORDERED_RE.match(raw)
        if ord_match:
            items = []
            while i < len(lines):
                m = ORDERED_RE.match(lines[i].strip())
                if not m:
                    break
                items.append(f"<li>{_inline_format(m.group(1).strip())}</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        if raw.startswith("#") and all(tok.startswith("#") for tok in raw.split()):
            tags = "".join(f'<span class="tag">{html.escape(tok)}</span>' for tok in raw.split())
            out.append(f'<div class="tag-list">{tags}</div>')
            i += 1
            continue

        para_lines = [_inline_format(raw)]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt.startswith(("#", "-", ">", "|", "<!--"))
                or ORDERED_RE.match(nxt)
            ):
                break
            para_lines.append(_inline_format(nxt))
            i += 1
        out.append(f'<p>{"<br />".join(para_lines)}</p>')

    body_html = "\n".join(out)
    json_ld_tag = _build_geo_json_ld(markdown_text)
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>블로그 미리보기</title>
{json_ld_tag}
<style>
  @page {{
    size: A4;
    margin: 12mm 14mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    color: #242933;
    font-family: "Apple SD Gothic Neo", "Pretendard", "Malgun Gothic", sans-serif;
    font-size: 14px;
    line-height: 1.7;
    word-break: keep-all;
    letter-spacing: -0.01em;
  }}
  .post {{
    max-width: 640px;
    margin: 0 auto;
  }}
  .meta-badge {{
    display: inline-block;
    padding: 4px 12px;
    border-radius: 999px;
    background: #f2f4f8;
    color: #4b5563;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.01em;
    margin-bottom: 12px;
  }}
  h1 {{
    font-size: 25px;
    line-height: 1.38;
    margin: 0 0 16px;
    color: #111827;
    font-weight: 800;
    letter-spacing: -0.02em;
  }}
  .title-rule {{
    border: 0;
    border-top: 1px solid #e5e7eb;
    margin: 0 0 22px;
  }}
  h2 {{
    font-size: 18px;
    line-height: 1.45;
    margin: 22px 0 10px;
    padding: 0 0 7px;
    border-bottom: 2px solid #191f28;
    color: #191f28;
    font-weight: 800;
    letter-spacing: -0.02em;
    break-after: avoid;
  }}
  h3 {{
    font-size: 15.5px;
    margin: 18px 0 8px;
    color: #191f28;
    break-after: avoid;
  }}
  p {{ margin: 0 0 10px; }}
  ul, ol {{
    margin: 6px 0 12px;
    padding-left: 20px;
  }}
  li {{ margin-bottom: 5px; }}
  strong {{
    color: #111827;
    background: linear-gradient(transparent 64%, rgba(255, 232, 92, 0.62) 64%);
    padding: 0 2px;
    font-weight: 700;
  }}
  .info-table {{
    width: 100%;
    border-collapse: collapse;
    margin: 14px 0 20px;
    font-size: 13px;
    break-inside: avoid;
  }}
  .info-table th, .info-table td {{
    border-top: 1px solid #e5e8eb;
    border-bottom: 1px solid #e5e8eb;
    padding: 10px 12px;
    text-align: left;
    vertical-align: top;
  }}
  .info-table th {{
    background: #f3f5f9;
    color: #191f28;
    font-weight: 700;
    border-top: 2px solid #191f28;
  }}
  .info-table tbody tr:nth-child(even) {{ background: #fafbfc; }}
  .post-image {{
    margin: 14px auto 16px;
    text-align: center;
    break-inside: avoid;
  }}
  .post-image img {{
    max-width: 88%;
    max-height: 335px;
    width: auto;
    height: auto;
    border-radius: 14px;
    border: 1px solid #e5e8eb;
    box-shadow: 0 8px 24px rgba(17, 24, 39, 0.08);
    display: block;
    margin: 0 auto;
  }}
  .post-image figcaption {{
    margin-top: 8px;
    font-size: 11.5px;
    color: #6b7684;
  }}
  .missing-image {{
    padding: 12px;
    border: 1px dashed #e8455a;
    color: #e8455a;
    margin: 12px 0;
    font-size: 12px;
  }}
  blockquote {{
    margin: 14px 0 16px;
    padding: 13px 16px;
    border-left: 4px solid #3182f6;
    background: #f4f8ff;
    border-radius: 10px;
    color: #1f2937;
    font-size: 13.5px;
    line-height: 1.75;
    break-inside: avoid;
  }}
  .section-rule {{
    border: 0;
    border-top: 1px solid #eceff3;
    margin: 24px 0;
  }}
  .tag-list {{
    margin-top: 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    break-inside: avoid;
  }}
  .tag {{
    display: inline-block;
    padding: 5px 12px;
    border-radius: 999px;
    background: #f2f4f6;
    color: #333d4b;
    font-size: 12px;
    font-weight: 600;
  }}
</style>
</head>
<body>
<article class="post">
{body_html}
</article>
</body>
</html>
"""


def build_blog_preview_pdf(run_id: str, *, runs_dir: Path | None = None) -> tuple[Path, Path]:
    """runs/{run_id}/06_publish/blog_post.md를 읽어 HTML과 PDF 미리보기를 생성한다."""
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    pub_dir = run_dir / "06_publish"
    md_path = pub_dir / "blog_post.md"
    if not md_path.is_file():
        raise FileNotFoundError(f"blog_post.md 파일이 없습니다: {md_path}")

    html_path = pub_dir / "blog_preview.html"
    pdf_path = pub_dir / "blog_preview.pdf"
    html_doc = render_blog_preview_html(
        md_path.read_text(encoding="utf-8"),
        meta_badge=f"네이버·티스토리 블로그 미리보기 · {run_id}",
    )
    html_path.write_text(html_doc, encoding="utf-8")

    chrome = _find_chrome_binary()
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    if not pdf_path.is_file():
        raise RuntimeError(f"PDF 파일 생성에 실패했습니다: {pdf_path}")
    return (html_path, pdf_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="블로그 마크다운 → 미리보기 PDF 생성기")
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    try:
        html_path, pdf_path = build_blog_preview_pdf(args.run_id)
        print(f"[OK] HTML 미리보기: {html_path}")
        print(f"[OK] PDF 미리보기: {pdf_path}")
        return 0
    except (FileNotFoundError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
