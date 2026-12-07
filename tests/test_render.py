import io
import unittest
from contextlib import redirect_stdout

from x_paper_radar.check_cmd import draft_claims_sha256
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.render_cmd import render_trace_page, run_render
from x_paper_radar.verify_cmd import run_verify
from x_paper_radar.xcheck_cmd import claim_fingerprint, trace_claim

from tests.support import RootCase


def _write_pair(quote: str) -> None:
    folder = paper_dir("2401.00001")
    write_json(
        folder / "paper.json",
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
    )
    write_json(
        folder / "draft.json",
        {
            "arxiv_id": "2401.00001",
            "lang": "ko",
            "post_url": "https://x.com/ada/status/1",
            "truncation_notes": [],
            "tldr": "위젯을 다룹니다.",
            "question": "위젯은 유용한가?",
            "method": "모델을 학습합니다.",
            "results": [{"claim": "유용합니다.", "quote": quote, "section": "1"}],
            "limitations": [{"text": "범위가 좁습니다.", "quote": "Widgets are useful.", "section": "1"}],
            "post_check": {
                "post_claim": "We solved agents.",
                "verdict": "overstated",
                "explanation": "그 범위의 주장은 없습니다.",
                "quote": "Widgets are useful.",
                "section": "1",
            },
        },
    )


class RenderTests(RootCase):
    def test_render_refuses_when_verify_has_fail(self) -> None:
        _write_pair("banana boats sail at dawn")
        self.assertEqual(run_verify("2401.00001"), 1)
        out = self.root / "site"
        code = run_render("2401.00001", str(out), allow_fail=False)
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_allow_fail_writes_a_warning_block(self) -> None:
        _write_pair("banana boats sail at dawn")
        run_verify("2401.00001")
        out = self.root / "site"
        code = run_render("2401.00001", str(out), allow_fail=True)
        self.assertEqual(code, 0)
        index = out / "widget-models" / "index.md"
        text = index.read_text(encoding="utf-8")
        self.assertIn("WARNING", text)
        self.assertIn("--allow-fail", text)
        self.assertIn("draft: true", text)

    def test_render_writes_frontmatter_and_korean_sections(self) -> None:
        _write_pair("Widgets are useful.")
        self.assertEqual(run_verify("2401.00001"), 0)
        out = self.root / "site"
        code = run_render("2401.00001", str(out))
        self.assertEqual(code, 0)
        text = (out / "widget-models" / "index.md").read_text(encoding="utf-8")
        self.assertNotIn("WARNING", text)
        self.assertIn("Semantic check not run", text)
        self.assertNotIn("How the word travelled", text)
        for heading in (
            "한 줄 요약",
            "핵심 질문",
            "방법",
            "결과",
            "한계",
            "X 글 주장 vs 논문",
            "검증 결과",
        ):
            self.assertIn(heading, text)
        self.assertIn('title: "Widget Models"', text)
        self.assertIn("draft: true", text)
        self.assertIn("source_paper:", text)
        self.assertIn("https://arxiv.org/abs/2401.00001", text)
        self.assertIn("source_post:", text)
        self.assertIn("https://x.com/ada/status/1", text)
        self.assertIn("> Widgets are useful.", text)
        self.assertIn("절 1", text)
        self.assertIn("| PASS |", text)

    def test_no_claim_renders_the_fixed_sentence(self) -> None:
        _write_pair("Widgets are useful.")
        folder = paper_dir("2401.00001")
        draft = read_json(folder / "draft.json")
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = "banana boats sail at dawn"
        draft["post_check"]["section"] = ""
        write_json(folder / "draft.json", draft)
        self.assertEqual(run_verify("2401.00001"), 0)
        out = self.root / "site"
        self.assertEqual(run_render("2401.00001", str(out)), 0)
        text = (out / "widget-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("No checkable claim in the post.", text)
        self.assertIn("no_claim", text)
        self.assertNotIn("banana boats", text)

    def test_render_refuses_when_a_quote_does_not_support_the_claim(self) -> None:
        _write_pair("Widgets are useful.")
        self.assertEqual(run_verify("2401.00001"), 0)
        folder = paper_dir("2401.00001")
        draft = read_json(folder / "draft.json")
        verify = read_json(folder / "verify.json")
        verify["semantic"] = {
            "draft_sha256": draft_claims_sha256(draft),
            "items": [
                {
                    "kind": "result",
                    "index": 0,
                    "support": "does_not_support",
                    "is_author_limitation": None,
                    "reason": "The quote is a caption.",
                }
            ],
        }
        write_json(folder / "verify.json", verify)
        out = self.root / "site"
        self.assertEqual(run_render("2401.00001", str(out), allow_fail=False), 1)
        self.assertFalse(out.exists())
        self.assertEqual(run_render("2401.00001", str(out), allow_fail=True), 0)
        text = (out / "widget-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("does not support its claim", text)
        self.assertIn("--allow-fail", text)
        self.assertNotIn("did not all match the paper", text)
        self.assertIn("| result 0 | does_not_support | - |", text)
        self.assertNotIn("Semantic check not run", text)

    def test_render_refuses_a_limitation_the_authors_did_not_state(self) -> None:
        _write_pair("Widgets are useful.")
        self.assertEqual(run_verify("2401.00001"), 0)
        folder = paper_dir("2401.00001")
        draft = read_json(folder / "draft.json")
        verify = read_json(folder / "verify.json")
        verify["semantic"] = {
            "draft_sha256": draft_claims_sha256(draft),
            "items": [
                {
                    "kind": "limitation",
                    "index": 0,
                    "support": "supports",
                    "is_author_limitation": False,
                    "reason": "This is a table caption.",
                }
            ],
        }
        write_json(folder / "verify.json", verify)
        out = self.root / "site"
        self.assertEqual(run_render("2401.00001", str(out)), 1)
        self.assertFalse(out.exists())

    def test_stale_semantic_warns_and_does_not_refuse(self) -> None:
        _write_pair("Widgets are useful.")
        self.assertEqual(run_verify("2401.00001"), 0)
        folder = paper_dir("2401.00001")
        verify = read_json(folder / "verify.json")
        verify["semantic"] = {
            "draft_sha256": "0" * 64,
            "items": [
                {
                    "kind": "result",
                    "index": 0,
                    "support": "does_not_support",
                    "is_author_limitation": None,
                    "reason": "STALE_REASON",
                }
            ],
        }
        write_json(folder / "verify.json", verify)
        out = self.root / "site"
        captured = io.StringIO()
        with redirect_stdout(captured):
            code = run_render("2401.00001", str(out))
        self.assertEqual(code, 0)
        text = (out / "widget-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("Semantic check not run", text)
        self.assertIn("Semantic check not run", captured.getvalue())
        self.assertNotIn("STALE_REASON", text)
        self.assertNotIn("does_not_support", text)


class TraceTableTests(unittest.TestCase):
    def test_trace_table_shows_the_xcheck_status_of_each_row(self) -> None:
        # a failed row must not look verified; a changed row is stale whatever its status
        base = {"stage": "news", "source": "@ada", "date": "2026-12-05", "phrase": "p", "url": "https://x.com/ada/status/1001"}
        fingerprint = claim_fingerprint(base["url"], trace_claim(base))

        def checked(status: str, **changes: object) -> dict:
            row = {**base, **changes}
            return {**row, "xcheck": {"status": status, "fingerprint": fingerprint}}

        spread = [
            checked("pass"),
            checked("fail"),
            checked("near"),
            checked("unavailable"),
            {**base, "url": "https://example.com/a"},
            checked("pass", phrase="edited later"),
            checked("fail", date="2026-12-06"),
            checked("pass", source="@mallory"),
            {**base, "xcheck": {"status": "pass"}},
        ]
        page = render_trace_page({"title": "T"}, {"term": "t", "definitions": [], "spread": spread})
        lines = [line for line in page.splitlines() if line.startswith("| ")]
        self.assertEqual(lines[0], "| stage | source · date | exact phrase | quote marks | shift | xcheck |")
        labels = [line.rsplit("|", 2)[1].strip() for line in lines[2:]]
        self.assertEqual(labels, ["pass", "fail", "near", "unavailable", "-", "stale", "stale", "stale", "stale"])
