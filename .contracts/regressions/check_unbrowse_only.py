#!/usr/bin/env python3
"""Standing regression check: deep-searcher uses UnbrowseCrawler exclusively (no FireCrawl/Crawl4AI/Jina/Docling)."""
import os
import py_compile
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
errors = []

wc_dir = os.path.join(ROOT, "deepsearcher", "loader", "web_crawler")
for bad in ("firecrawl_crawler.py", "crawl4ai_crawler.py", "jina_crawler.py", "docling_crawler.py"):
    if os.path.exists(os.path.join(wc_dir, bad)):
        errors.append(f"Legacy crawler still exists: {bad}")

if not os.path.isfile(os.path.join(wc_dir, "unbrowse_crawler.py")):
    errors.append("Missing unbrowse_crawler.py")
if not os.path.isfile(os.path.join(wc_dir, "unbrowse", "client.py")):
    errors.append("Missing vendored official unbrowse SDK")

FORBIDDEN = re.compile(
    r"\b(FireCrawlCrawler|Crawl4AICrawler|JinaCrawler|DoclingCrawler|firecrawl-py|crawl4ai|FIRECRAWL_API_KEY|JINA_API_TOKEN|JINAAI_API_KEY|FirecrawlApp)\b",
)

for rel in ("pyproject.toml", "env.example", "deepsearcher/config.yaml", "deepsearcher/loader/web_crawler/__init__.py"):
    fp = os.path.join(ROOT, rel)
    if os.path.isfile(fp):
        txt = open(fp, encoding="utf-8", errors="replace").read()
        for m in FORBIDDEN.finditer(txt):
            line = txt.count("\n", 0, m.start()) + 1
            errors.append(f"Forbidden legacy crawler ref '{m.group(0)}' at {rel}:{line}")

cfg = open(os.path.join(ROOT, "deepsearcher", "config.yaml"), encoding="utf-8").read()
if 'provider: "UnbrowseCrawler"' not in cfg:
    errors.append("deepsearcher/config.yaml does not set web_crawler provider to UnbrowseCrawler")

for fn in ("base.py", "__init__.py", "unbrowse_crawler.py"):
    fp = os.path.join(wc_dir, fn)
    if os.path.isfile(fp):
        try:
            py_compile.compile(fp, doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(f"Syntax error in {fn}: {exc}")

if not os.path.isfile(os.path.join(ROOT, ".github", "workflows", "main-source-guard.yml")):
    errors.append("Missing .github/workflows/main-source-guard.yml")
agents_md = os.path.join(ROOT, "AGENTS.md")
if not os.path.isfile(agents_md) or "Branching rules (mandatory)" not in open(agents_md, encoding="utf-8").read():
    errors.append("Missing mandatory branching rules in AGENTS.md")

if errors:
    print(f"FAIL: {len(errors)} violation(s):")
    for e in errors[:30]:
        print(f"  - {e}")
    sys.exit(1)

print("PASS: deep-searcher is strictly Unbrowse-only (UnbrowseCrawler sole crawler, 0 FireCrawl/Crawl4AI/Jina/Docling refs, vendored SDK & governance present)")
