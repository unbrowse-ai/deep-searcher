#!/usr/bin/env python3
"""Live E2E regression check: UnbrowseCrawler fetches real Markdown Document from local unbrowse-node."""
import importlib.util
import os
import shutil
import subprocess
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def get_token():
    tok = (os.environ.get("UNBROWSE_AGENT_TOKEN") or "").strip()
    if tok:
        return tok
    if shutil.which("unbrowse-node"):
        p = subprocess.run(["unbrowse-node", "agent", "token"], text=True, capture_output=True)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    return ""


def main():
    tok = get_token()
    if not tok:
        print("FAIL: UNBROWSE_AGENT_TOKEN unavailable")
        sys.exit(1)
    os.environ.setdefault("UNBROWSE_NODE", "http://127.0.0.1:7788")
    os.environ["UNBROWSE_AGENT_TOKEN"] = tok

    # Load unbrowse_crawler cleanly even in a minimal stdlib environment
    if "langchain_core.documents" not in sys.modules:
        try:
            import langchain_core.documents  # noqa: F401
        except ImportError:
            @dataclass
            class _Doc:
                page_content: str
                metadata: dict = field(default_factory=dict)
            lc = types.ModuleType("langchain_core")
            lcd = types.ModuleType("langchain_core.documents")
            lcd.Document = _Doc
            sys.modules["langchain_core"] = lc
            sys.modules["langchain_core.documents"] = lcd

    sys.path.insert(0, str(ROOT))
    # Avoid deepsearcher/__init__.py heavy deps (pymilvus/openai) during lightweight import
    ds_pkg = types.ModuleType("deepsearcher")
    ds_pkg.__path__ = [str(ROOT / "deepsearcher")]
    sys.modules.setdefault("deepsearcher", ds_pkg)
    ld_pkg = types.ModuleType("deepsearcher.loader")
    ld_pkg.__path__ = [str(ROOT / "deepsearcher" / "loader")]
    sys.modules.setdefault("deepsearcher.loader", ld_pkg)

    from deepsearcher.loader.web_crawler import UnbrowseCrawler

    crawler = UnbrowseCrawler()
    docs = crawler.crawl_url("https://www.rust-lang.org")
    if not docs or len(docs[0].page_content) < 200:
        print(f"FAIL: expected rich Document from rust-lang.org, got {docs}")
        sys.exit(1)
    meta = docs[0].metadata
    if meta.get("source") != "unbrowse" or not meta.get("title"):
        print(f"FAIL: unexpected metadata: {meta}")
        sys.exit(1)
    print(
        f"PASS: deep-searcher UnbrowseCrawler live E2E verified "
        f"(docs={len(docs)}, chars={len(docs[0].page_content)}, title={meta['title']!r}, how={meta.get('how')})"
    )


if __name__ == "__main__":
    main()
