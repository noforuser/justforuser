"""Append verbatim third-party license texts from installed Python & npm packages into THIRD_PARTY_NOTICES.txt."""
from __future__ import annotations

import importlib.metadata as importlib_meta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "THIRD_PARTY_NOTICES.txt"

PY_PACKAGES = [
    "fastapi",
    "starlette",
    "uvicorn",
    "pydantic",
    "pydantic_core",
    "httpx",
    "httpcore",
    "anyio",
    "h11",
    "certifi",
    "idna",
    "python-dotenv",
    "click",
    "colorama",
    "rich",
    "pygments",
    "tree-sitter",
    "tree-sitter-javascript",
    "tree-sitter-typescript",
    "tree-sitter-java",
    "tree-sitter-go",
    "pywebview",
    "pythonnet",
    "clr_loader",
    "bottle",
    "cffi",
    "pycparser",
]

NPM_PACKAGES = [
    "react",
    "react-dom",
    "scheduler",
    "cytoscape",
    "cytoscape-fcose",
    "cose-base",
    "layout-base",
]


def _find_py_license(pkg: str) -> str | None:
    try:
        dist = importlib_meta.distribution(pkg)
    except importlib_meta.PackageNotFoundError:
        return None
    for f in dist.files or []:
        name_up = f.name.upper()
        if any(k in name_up for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE")):
            p = Path(dist.locate_file(f))
            if p.is_file():
                try:
                    return p.read_text(encoding="utf-8", errors="replace").strip()
                except OSError:
                    continue
    return None


def _find_npm_license(pkg: str) -> str | None:
    pkg_dir = ROOT / "web" / "node_modules" / pkg
    if not pkg_dir.is_dir():
        return None
    for cand in sorted(pkg_dir.iterdir()):
        if cand.is_file() and any(k in cand.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE")):
            try:
                return cand.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
    return None


def main() -> None:
    header = OUT.read_text(encoding="utf-8").split("\n========================================================================\n")[0].rstrip()
    sections: list[str] = [
        header,
        "\n========================================================================",
        "VERBATIM THIRD-PARTY LICENSE & COPYRIGHT NOTICES",
        "========================================================================\n",
    ]
    for pkg in PY_PACKAGES:
        txt = _find_py_license(pkg)
        if txt:
            sections.append(f"--- [Python] {pkg} ---\n{txt}\n")
    for pkg in NPM_PACKAGES:
        txt = _find_npm_license(pkg)
        if txt:
            sections.append(f"--- [Web UI] {pkg} ---\n{txt}\n")
    OUT.write_text("\n".join(sections).rstrip() + "\n", encoding="utf-8")
    print(f"Updated {OUT} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
