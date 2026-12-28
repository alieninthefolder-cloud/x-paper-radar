import http.client
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

from x_paper_radar.browse_cmd import (
    allowed_host,
    catalog,
    load_item,
    make_server,
    run_browse,
    web_dir,
)
from x_paper_radar.cli import main

from tests.support import RootCase

REPO = Path(__file__).resolve().parents[1]


class ExampleCatalogTests(unittest.TestCase):
    def test_repo_examples_expose_title_verdict_and_kind(self) -> None:
        items = {item["id"]: item for item in catalog(REPO) if item["source"] == "examples"}
        duo = items["duodiscover-scaling-autonomous-discovery-beyond-the"]
        self.assertEqual(duo["verdict"], "overstated")
        self.assertEqual(duo["arxiv_id"], "2610.17184")
        self.assertEqual(duo["kind"], "explainer")
        self.assertNotIn("markdown", duo)
        self.assertIn("DuoDiscover", duo["title"])
        self.assertEqual(
            items["fantastic-ml-discoveries-and-where-to-find-them-expert"]["verdict"],
            "no_claim",
        )
        self.assertEqual(items["cache-engineering-for-agents"]["verdict"], "supported")
        pain = items["the-pain-axis-llms-represent-self-directed-harm-and-act-on"]
        self.assertEqual(pain["kind"], "trace")
        self.assertEqual(pain["arxiv_id"], "2609.16247")
        self.assertEqual(pain["verdict"], "")
        page = load_item(REPO, "examples", pain["id"])
        self.assertFalse(page["markdown"].lstrip().startswith("---"))
        self.assertIn("How the word travelled", page["markdown"])
        self.assertEqual(page["source_post"], "")


class PaperCatalogTests(RootCase):
    def test_generated_files_are_listed_and_readable(self) -> None:
        folder = self.root / "papers" / "2401.00001"
        folder.mkdir(parents=True)
        (folder / "paper.json").write_text(
            json.dumps(
                {
                    "id": "2401.00001",
                    "title": "Widget Models",
                    "authors": ["Ada Lovelace"],
                    "date": "2024-01-15",
                    "url": "https://arxiv.org/abs/2401.00001",
                    "fulltext_available": True,
                    "sections": [
                        {"number": "1", "heading": "Introduction", "text": "Widgets are useful."},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (folder / "draft.json").write_text(
            json.dumps(
                {
                    "tldr": "위젯을 다룹니다.",
                    "question": "유용한가?",
                    "method": "모델을 학습합니다.",
                    "post_url": "javascript:alert(1)",
                    "results": [{"claim": "유용합니다.", "quote": "Widgets are useful.", "section": "1"}],
                    "limitations": [],
                    "post_check": {
                        "post_claim": "We solved agents.",
                        "verdict": "overstated",
                        "explanation": "그 범위의 주장은 없습니다.",
                        "quote": "Widgets are useful.",
                        "section": "1",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (folder / "verify.json").write_text(
            json.dumps({"arxiv_id": "2401.00001", "passed": True, "checks": []}),
            encoding="utf-8",
        )
        items = [item for item in catalog(self.root) if item["source"] == "papers"]
        self.assertEqual(len(items), 1)
        card = items[0]
        self.assertEqual(card["title"], "Widget Models")
        self.assertEqual(card["kind"], "explainer")
        self.assertEqual(card["verdict"], "overstated")
        self.assertEqual(card["authors"], "Ada Lovelace")
        self.assertTrue(card["verify_passed"])
        self.assertNotIn("draft", card)
        detail = load_item(self.root, "papers", "2401.00001")
        self.assertEqual(detail["draft"]["tldr"], "위젯을 다룹니다.")
        self.assertEqual(detail["source_post"], "")
        self.assertEqual(detail["paper"]["sections"][0]["heading"], "Introduction")
        self.assertFalse(detail["paper"]["sections"][0]["truncated"])

    def test_bad_json_is_reported_and_long_sections_are_cut(self) -> None:
        folder = self.root / "papers" / "2401.00002"
        folder.mkdir(parents=True)
        (folder / "draft.json").write_text("{", encoding="utf-8")
        long_text = "가" * 12050
        other = self.root / "papers" / "2401.00003"
        other.mkdir(parents=True)
        (other / "paper.json").write_text(
            json.dumps(
                {
                    "id": "2401.00003",
                    "title": "Long section",
                    "sections": [{"number": "", "heading": "Abstract", "text": long_text}],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        broken = load_item(self.root, "papers", "2401.00002")
        self.assertIn("draft.json: JSONDecodeError", broken["errors"])
        self.assertIsNone(broken["draft"])
        self.assertEqual(broken["title"], "2401.00002")
        long_item = load_item(self.root, "papers", "2401.00003")
        section = long_item["paper"]["sections"][0]
        self.assertTrue(section["truncated"])
        self.assertEqual(section["text_chars"], 12050)
        self.assertEqual(len(section["text"]), 12000)
        self.assertEqual(long_item["kind"], "paper")
        self.assertIn("가", long_item["summary"])

    def test_skips_folders_and_symlinks_outside_the_root(self) -> None:
        ignored = self.root / "papers" / "not-an-id"
        ignored.mkdir(parents=True)
        (ignored / "paper.json").write_text("{}", encoding="utf-8")
        with tempfile.TemporaryDirectory() as raw:
            outside = Path(raw) / "paper"
            outside.mkdir()
            (outside / "paper.json").write_text(
                json.dumps({"id": "2401.00999", "title": "Outside"}),
                encoding="utf-8",
            )
            link = self.root / "papers" / "2401.00999"
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(outside)
            ids = [item["id"] for item in catalog(self.root) if item["source"] == "papers"]
        self.assertEqual(ids, [])
        with self.assertRaises(KeyError):
            load_item(self.root, "papers", "2401.00999")
        with self.assertRaises(ValueError):
            load_item(self.root, "examples", "../secret")
        with self.assertRaises(ValueError):
            load_item(self.root, "other", "2401.00001")

    def test_browse_refuses_a_public_bind_and_a_bad_port(self) -> None:
        self.assertEqual(run_browse("0.0.0.0", 8765), 1)
        self.assertEqual(run_browse("127.0.0.1", 0), 1)
        self.assertEqual(run_browse("127.0.0.1", 70000), 1)


class ServerTests(RootCase):
    def test_local_server_serves_the_page_and_rejects_bad_paths(self) -> None:
        folder = self.root / "examples" / "widget-note"
        folder.mkdir(parents=True)
        (folder / "index.md").write_text(
            "\n".join(
                [
                    "---",
                    'title: "위젯"',
                    'summary: "짧은 요약"',
                    'date: "2024-01-15"',
                    "draft: true",
                    'source_paper: "https://arxiv.org/abs/2401.00001"',
                    'source_post: "https://x.com/ada/status/1"',
                    "---",
                    "",
                    "# 위젯",
                    "",
                    "## 한 줄 요약",
                    "",
                    "짧은 요약",
                    "",
                    "- 판정: overstated",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        server = make_server(self.root, web_dir(), "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            base = f"http://{host}:{port}"
            with urllib.request.urlopen(base + "/api/catalog", timeout=5) as response:
                payload = json.load(response)
            self.assertEqual(payload["items"][0]["title"], "위젯")
            self.assertEqual(payload["items"][0]["verdict"], "overstated")
            with urllib.request.urlopen(base + "/", timeout=5) as response:
                html = response.read().decode("utf-8")
            self.assertIn("논문 레이더", html)
            with urllib.request.urlopen(base + "/app.js", timeout=5) as response:
                self.assertIn("불러오는 중", response.read().decode("utf-8"))
            with urllib.request.urlopen(
                base + "/api/item?source=examples&id=widget-note", timeout=5
            ) as response:
                page = json.load(response)
            self.assertIn("## 한 줄 요약", page["markdown"])
            self.assertNotIn("title:", page["markdown"])
            with self.assertRaises(urllib.error.HTTPError) as bad_id:
                urllib.request.urlopen(base + "/api/item?source=examples&id=../secret", timeout=5)
            self.assertEqual(bad_id.exception.code, 400)
            with self.assertRaises(urllib.error.HTTPError) as missing:
                urllib.request.urlopen(base + "/api/item?source=papers&id=2401.00001", timeout=5)
            self.assertEqual(missing.exception.code, 404)
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/../README.md")
            response = conn.getresponse()
            self.assertEqual(response.status, 404)
            response.read()
            conn.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_rejects_a_host_header_that_is_not_local(self) -> None:
        self.assertTrue(allowed_host("127.0.0.1"))
        self.assertTrue(allowed_host("localhost:8765"))
        self.assertTrue(allowed_host("[::1]:8765"))
        self.assertFalse(allowed_host("evil.example"))
        self.assertFalse(allowed_host("127.0.0.1.evil.example"))
        self.assertFalse(allowed_host("localhost:70000"))
        self.assertFalse(allowed_host(""))
        server = make_server(self.root, web_dir(), "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/api/catalog", headers={"Host": "evil.example"})
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            conn.close()
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/api/catalog", headers={"Host": f"127.0.0.1:{port}"})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
            conn.close()
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/", headers={"Host": f"localhost:{port}"})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
            conn.close()
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/api/catalog", headers={"Host": "[::1]"})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
            conn.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_help_names_the_browse_command(self) -> None:
        buffer = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            with redirect_stdout(buffer):
                main(["browse", "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("browse", buffer.getvalue())
