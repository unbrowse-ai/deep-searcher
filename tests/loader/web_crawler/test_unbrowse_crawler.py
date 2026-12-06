import sys
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[3]
if "langchain_core.documents" not in sys.modules:
    @dataclass
    class _Doc:
        page_content: str
        metadata: dict = field(default_factory=dict)
    lc = types.ModuleType("langchain_core")
    lcd = types.ModuleType("langchain_core.documents")
    lcd.Document = _Doc
    sys.modules["langchain_core"] = lc
    sys.modules["langchain_core.documents"] = lcd

ds_pkg = types.ModuleType("deepsearcher")
ds_pkg.__path__ = [str(ROOT / "deepsearcher")]
sys.modules.setdefault("deepsearcher", ds_pkg)
ld_pkg = types.ModuleType("deepsearcher.loader")
ld_pkg.__path__ = [str(ROOT / "deepsearcher" / "loader")]
sys.modules.setdefault("deepsearcher.loader", ld_pkg)

from deepsearcher.loader.web_crawler import UnbrowseCrawler  # noqa: E402
from deepsearcher.loader.web_crawler.unbrowse_crawler import _to_markdown, _unwrap_eval  # noqa: E402


class TestUnbrowseCrawler(unittest.TestCase):
    def test_unwrap_eval_nested_json(self):
        self.assertEqual(_unwrap_eval('"{\\"title\\": \\"Hello\\"}"'), {"title": "Hello"})

    def test_to_markdown(self):
        md = _to_markdown({"title": "Rust", "description": "Fast", "text": "Body"})
        self.assertIn("# Rust", md)
        self.assertIn("> Fast", md)
        self.assertIn("Body", md)

    def test_single_url_uses_cached_route_first(self):
        crawler = UnbrowseCrawler(node_url="http://127.0.0.1:7788", agent_token="tok")
        mock_res = MagicMock()
        mock_res.how = "called"
        mock_res.result.ok = True
        mock_res.result.data = {"title": "Test", "text": "Content", "links": []}
        crawler._client = MagicMock()
        crawler._client.do.return_value = mock_res
        docs = crawler.crawl_url("https://example.org/a")
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].metadata["source"], "unbrowse")
        self.assertEqual(docs[0].metadata["how"], "called")
        self.assertIn("# Test", docs[0].page_content)

    def test_rejects_invalid_node_url(self):
        with self.assertRaises(ValueError):
            UnbrowseCrawler(node_url="ftp://127.0.0.1:7788")


if __name__ == "__main__":
    unittest.main()
