"""Build self-contained HTML pages (figures embedded) from the audit markdown docs.

Handles the small markdown subset these docs use: headings, paragraphs, bullet and
numbered lists, tables, images, bold, inline code. Project env:
uv run python scripts/build_report_html.py
"""

import base64
import html
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
DOCS_DIR: Path = ROOT_DIR / "docs"
PAGES: tuple[str, ...] = ("audit-summary", "audit-report", "reversal-report")
CSS: str = (
    "body{font:16px/1.55 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d1d1f}"
    "table{border-collapse:collapse;margin:1rem 0;font-size:14px}td,th{border:1px solid #ccc;padding:4px 8px}"
    "th{background:#f3f3f3}code{background:#f3f3f3;padding:1px 4px;border-radius:3px}img{max-width:100%}"
    "h1,h2{border-bottom:1px solid #e3e3e3;padding-bottom:.2rem}"
)

logger = get_logger(__name__)


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)


def embed(src: str) -> str:
    path = (DOCS_DIR / src).resolve()
    if not path.exists():
        return src
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def convert(md: str) -> str:
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if m := re.match(r"^(#{1,4}) (.*)", line):
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
        elif m := re.match(r"^!\[(.*)\]\((.*)\)", line):
            out.append(f'<p><img alt="{html.escape(m[1])}" src="{embed(m[2])}"></p>')
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[\s\-|]+\|$", lines[i]):
                    rows.append(
                        [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    )
                i += 1
            i -= 1
            head, *body = rows
            out.append(
                "<table><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr>"
            )
            out += [
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
                for r in body
            ]
            out.append("</table>")
        elif re.match(r"^(- |\d+\. )", line):
            tag = "ul" if line.startswith("- ") else "ol"
            items = []
            while i < len(lines) and re.match(r"^(- |\d+\. )", lines[i]):
                items.append(
                    f"<li>{inline(re.sub(r'^(- |\d+\. )', '', lines[i]))}</li>"
                )
                i += 1
            i -= 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        elif line.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(html.escape(lines[i]))
                i += 1
            out.append("<pre>" + "\n".join(block) + "</pre>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
        i += 1
    return "\n".join(out)


def main() -> None:
    for name in PAGES:
        src = DOCS_DIR / f"{name}.md"
        if not src.exists():
            log_event(
                logger, "report.html", "rejected", reason="missing_source", target=name
            )
            continue
        body = convert(src.read_text())
        page = f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{name}</title><style>{CSS}</style></head><body>{body}</body></html>'
        (DOCS_DIR / f"{name}.html").write_text(page)
        log_event(logger, "report.html", "ok", target=name, bytes=len(page))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=report.html outcome=error reason=unhandled")
        sys.exit(1)
