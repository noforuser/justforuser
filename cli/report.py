"""Standalone HTML report: the built web dashboard with all assets + analysis data inlined."""
from __future__ import annotations

import json
import re
from pathlib import Path

from engine.analyzer import Analysis

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


def build_report(analysis: Analysis, out: Path) -> Path:
    index = WEB_DIST / "index.html"
    if not index.exists():
        raise FileNotFoundError(
            f"Web dashboard is not built yet ({index}). Run `npm install && npm run build` inside web/."
        )
    html = index.read_text(encoding="utf-8")

    def inline_script(m: re.Match) -> str:
        src = m.group(1)
        js = (WEB_DIST / src.lstrip("/")).read_text(encoding="utf-8")
        js = js.replace("</script", "<\\/script")
        return f'<script type="module">{js}</script>'

    def inline_css(m: re.Match) -> str:
        href = m.group(1)
        css = (WEB_DIST / href.lstrip("/")).read_text(encoding="utf-8")
        return f"<style>{css}</style>"

    html = re.sub(r'<script[^>]*type="module"[^>]*src="([^"]+)"[^>]*></script>', inline_script, html)
    html = re.sub(r'<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"[^>]*>', inline_css, html)

    data = json.dumps(analysis.to_dict(with_snippets=True), ensure_ascii=False)
    data = data.replace("</", "<\\/")
    html = html.replace("<head>", f"<head><script>window.__JFU_DATA__ = {data};</script>", 1)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
