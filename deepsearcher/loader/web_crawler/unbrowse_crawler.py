"""Unbrowse-only web crawler for DeepSearcher.

Replaces FireCrawlCrawler, Crawl4AICrawler, JinaCrawler, and DoclingCrawler
using the vendored official zero-dependency `unbrowse` Python SDK talking to
the local Unbrowse node (`UNBROWSE_NODE` / `UNBROWSE_URL`, default
`http://127.0.0.1:7788`).
"""
from __future__ import annotations

import collections
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any, List, Optional

from langchain_core.documents import Document

from deepsearcher.loader.web_crawler.base import BaseCrawler

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from unbrowse import Unbrowse, UnbrowseError  # noqa: E402

DEFAULT_NODE_URL = "http://127.0.0.1:7788"
PAGE_GOAL = "Read page title, text content, headings, and links"

_DOM_EXTRACT_JS = (
    'JSON.stringify({'
    'title: document.title || "", '
    'description: (document.querySelector("meta[name=\\"description\\"]") || {}).content || "", '
    'headings: Array.from(document.querySelectorAll("h1,h2,h3,h4")).slice(0,100)'
    '.map(h => h.tagName + ": " + (h.innerText || "").replace(/\\s+/g, " ").trim()), '
    'links: Array.from(document.querySelectorAll("a[href]")).slice(0,250)'
    '.map(a => a.href).filter(u => u && /^https?:/i.test(u)), '
    'text: (document.body ? document.body.innerText : "").slice(0,100000)'
    '})'
)


def _resolve_token(explicit: Optional[str] = None) -> str:
    tok = (explicit or os.getenv("UNBROWSE_AGENT_TOKEN") or "").strip()
    if tok:
        return tok
    for binary in ("unbrowse-node", "unbrowse"):
        exe = shutil.which(binary)
        if not exe:
            continue
        try:
            p = subprocess.run([exe, "agent", "token"], text=True, capture_output=True, timeout=5)
            if p.returncode == 0 and p.stdout.strip():
                return p.stdout.strip().splitlines()[-1].strip()
        except Exception:
            pass
    return ""


def _unwrap_eval(raw: Any) -> dict[str, Any]:
    val = raw
    for _ in range(3):
        if isinstance(val, dict):
            return val
        if isinstance(val, str) and val.strip():
            try:
                val = json.loads(val)
                continue
            except Exception:
                return {"text": val}
        break
    return {}


def _to_markdown(data: dict[str, Any]) -> str:
    parts: List[str] = []
    title = str(data.get("title") or "").strip()
    desc = str(data.get("description") or "").strip()
    text = str(data.get("text") or "").strip()
    if title:
        parts.append(f"# {title}")
    if desc:
        parts.append(f"> {desc}")
    if text:
        parts.append(text)
    return "\n\n".join(parts)


class UnbrowseCrawler(BaseCrawler):
    """Web crawler backed exclusively by a local Unbrowse node."""

    def __init__(
        self,
        node_url: Optional[str] = None,
        agent_token: Optional[str] = None,
        timeout: float = 120.0,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        raw = (
            node_url
            or os.getenv("UNBROWSE_NODE")
            or os.getenv("UNBROWSE_URL")
            or DEFAULT_NODE_URL
        ).strip()
        p = urllib.parse.urlparse(raw)
        if p.scheme not in ("http", "https") or not p.netloc:
            raise ValueError(f"Invalid UNBROWSE_NODE URL: {raw!r}")
        self.base_url = f"{p.scheme}://{p.netloc}"
        self.token = _resolve_token(agent_token)
        self.timeout = float(timeout)
        self._client = Unbrowse(token=self.token or None, base_url=self.base_url, timeout=self.timeout)

    def _fetch_one(self, url: str) -> tuple[Document, List[str]]:
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or ""
        data: Any = None
        how = "browse"

        try:
            res = self._client.do(PAGE_GOAL, url=url, fields=["*"], browser="never")
            if res.how in ("called", "network", "learned") and res.result and res.result.ok and res.result.data:
                data = res.result.data if isinstance(res.result.data, dict) else {"text": str(res.result.data)}
                how = res.how
        except UnbrowseError:
            pass

        if data is None:
            open_reply = self._client.browse(["open", url], site=host, goal=PAGE_GOAL, timeout=min(self.timeout, 60.0))
            if getattr(open_reply, "needs_owner", False):
                raise RuntimeError(f"Page requires owner interaction: {open_reply.output[:200]}")
            ev = self._client.browse(["eval", _DOM_EXTRACT_JS], site=host, timeout=min(self.timeout, 30.0))
            data = _unwrap_eval(getattr(ev, "output", ""))
            how = "browse"

        title = str(data.get("title") or "").strip()
        if any(tok in title.lower() for tok in ("just a moment...", "attention required", "verify you are human")):
            raise RuntimeError(f"Blocked by site challenge page ({title!r}); refusing to bypass")

        raw_links = data.get("links") or []
        links: List[str] = []
        for lk in raw_links:
            if isinstance(lk, str) and lk.startswith(("http://", "https://")):
                links.append(lk)
            elif isinstance(lk, dict) and isinstance(lk.get("url"), str) and lk["url"].startswith(("http://", "https://")):
                links.append(lk["url"])

        doc = Document(
            page_content=_to_markdown(data),
            metadata={
                "reference": url,
                "url": url,
                "title": title,
                "description": str(data.get("description") or "").strip(),
                "source": "unbrowse",
                "how": how,
            },
        )
        return doc, links

    def crawl_url(
        self,
        url: str,
        max_depth: Optional[int] = None,
        limit: Optional[int] = None,
        allow_backward_links: Optional[bool] = None,
        **_: Any,
    ) -> List[Document]:
        """Crawl a single URL, or recursively BFS same-host links when max_depth/limit is set."""
        if max_depth is None and limit is None and allow_backward_links is None:
            doc, _ = self._fetch_one(url)
            return [doc]

        depth_cap = max(0, int(max_depth if max_depth is not None else 2))
        page_cap = max(1, int(limit if limit is not None else 20))
        allow_back = bool(allow_backward_links)
        root_parsed = urllib.parse.urlparse(url)
        root_host = (root_parsed.hostname or "").lower()
        root_prefix = root_parsed.path.rstrip("/")

        queue: collections.deque[tuple[str, int]] = collections.deque([(url, 0)])
        visited = set()
        docs: List[Document] = []

        while queue and len(docs) < page_cap:
            cur, d = queue.popleft()
            norm = cur.split("#", 1)[0].rstrip("/")
            if norm in visited:
                continue
            visited.add(norm)
            try:
                doc, links = self._fetch_one(cur)
                docs.append(doc)
            except Exception:
                continue
            if d >= depth_cap:
                continue
            for nxt in links:
                np = urllib.parse.urlparse(nxt)
                if (np.hostname or "").lower() != root_host:
                    continue
                if not allow_back and root_prefix and not np.path.startswith(root_prefix):
                    continue
                nnorm = nxt.split("#", 1)[0].rstrip("/")
                if nnorm not in visited:
                    queue.append((nxt.split("#", 1)[0], d + 1))

        return docs
