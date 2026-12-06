import json

from x_paper_radar.check_cmd import draft_claims_sha256
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.verify_cmd import run_verify, verify_draft

from tests.support import RootCase


def _paper() -> dict:
    return {
        "id": "2401.00001",
        "title": "Widget Models",
        "authors": ["Ada Lovelace"],
        "date": "2024-01-15",
        "url": "https://arxiv.org/abs/2401.00001",
        "fulltext_available": True,
        "sections": [
            {"number": "1", "heading": "Introduction", "text": "Widgets are useful."},
            {"number": "2", "heading": "Method", "text": "We train a model."},
        ],
    }


def _draft(result_quote: str, result_section: str, limit_section: str = "2") -> dict:
    return {
        "tldr": "요약",
        "question": "질문",
        "method": "방법",
        "results": [{"claim": "유용하다", "quote": result_quote, "section": result_section}],
        "limitations": [{"text": "한계", "quote": "We train a model.", "section": limit_section}],
        "post_check": {
            "post_claim": "We solved agents.",
            "verdict": "overstated",
            "explanation": "그 문장은 없습니다.",
            "quote": "Widgets are useful.",
            "section": "1",
        },
    }


class VerifyTests(RootCase):
    def test_pass_when_every_quote_is_in_the_cited_section(self) -> None:
        report = verify_draft(_paper(), _draft("Widgets are useful.", "1"))
        self.assertTrue(report["passed"])
        self.assertTrue(all(check["status"] == "PASS" for check in report["checks"]))
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(result["section"], "1 Introduction")
        self.assertEqual(result["reason"], "exact")

    def test_duplicate_results_heading_uses_the_section_that_contains_the_quote(self) -> None:
        quote = "The appendix states the bound."
        paper = _paper()
        paper["sections"] = [
            {"number": "1", "heading": "Introduction", "text": "Widgets are useful."},
            {"number": "2", "heading": "Method", "text": "We train a model."},
            {"number": "5.2", "heading": "Results", "text": "The main experiment uses another metric."},
            {"number": "", "heading": "Results", "text": quote},
        ]
        report = verify_draft(paper, _draft(quote, "Results"))
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["ratio"], 1.0)
        self.assertEqual(result["section"], "Results")
        self.assertIn("ambiguous_label", result["reason"])
        self.assertTrue(report["passed"])
        numbered = verify_draft(paper, _draft("The main experiment uses another metric.", "5.2"))
        numbered_result = next(check for check in numbered["checks"] if check["kind"] == "result")
        self.assertEqual(numbered_result["status"], "PASS")
        self.assertEqual(numbered_result["section"], "5.2 Results")
        self.assertNotIn("ambiguous_label", numbered_result["reason"])

    def test_fail_on_low_fuzzy_ratio_and_missing_section(self) -> None:
        report = verify_draft(
            _paper(),
            _draft("banana boats sail at dawn", "9", limit_section="9"),
        )
        self.assertFalse(report["passed"])
        reasons = {(check["kind"], check["reason"]) for check in report["checks"]}
        self.assertIn(("result", "missing_section"), reasons)
        self.assertIn(("limitation", "missing_section"), reasons)

    def test_fail_when_quote_is_not_in_an_existing_section(self) -> None:
        report = verify_draft(_paper(), _draft("banana boats sail at dawn", "1"))
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["reason"], "below_threshold")
        self.assertLess(result["ratio"], 0.92)
        self.assertFalse(report["passed"])

    def test_fuzzy_quote_at_threshold_passes(self) -> None:
        paper = _paper()
        paper["sections"][0]["text"] = "a" * 100
        report = verify_draft(paper, _draft("a" * 92 + "b" * 8, "1"))
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["reason"], "fuzzy")

    def test_run_verify_writes_report_and_exits_1_on_fail(self) -> None:
        folder = paper_dir("2401.00001")
        write_json(folder / "paper.json", _paper())
        write_json(folder / "draft.json", _draft("not in the paper", "1"))
        code = run_verify("2401.00001")
        self.assertEqual(code, 1)
        report_path = folder / "verify.json"
        self.assertTrue(report_path.is_file())
        stored = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(stored["passed"])
        self.assertTrue(any(check["status"] == "FAIL" for check in stored["checks"]))

    def test_no_claim_skips_the_post_quote_check(self) -> None:
        draft = _draft("Widgets are useful.", "1")
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = "banana boats sail at dawn"
        draft["post_check"]["section"] = ""
        report = verify_draft(_paper(), draft)
        post = next(check for check in report["checks"] if check["kind"] == "post_check")
        self.assertEqual(post["status"], "PASS")
        self.assertEqual(post["reason"], "no_claim")
        self.assertIsNone(post["ratio"])
        self.assertTrue(report["passed"])

    def test_no_claim_still_checks_result_quotes(self) -> None:
        draft = _draft("banana boats sail at dawn", "1")
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = ""
        draft["post_check"]["section"] = ""
        report = verify_draft(_paper(), draft)
        post = next(check for check in report["checks"] if check["kind"] == "post_check")
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(post["reason"], "no_claim")
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(report["passed"])

    def test_empty_quote_fails(self) -> None:
        report = verify_draft(_paper(), _draft("   ", "1"))
        result = next(check for check in report["checks"] if check["kind"] == "result")
        self.assertEqual(result["reason"], "empty_quote")
        self.assertEqual(result["status"], "FAIL")

    def test_verify_keeps_semantic_only_for_the_same_claims_and_quotes(self) -> None:
        folder = paper_dir("2401.00001")
        write_json(folder / "paper.json", _paper())
        draft = _draft("Widgets are useful.", "1")
        write_json(folder / "draft.json", draft)
        self.assertEqual(run_verify("2401.00001"), 0)
        items = [
            {
                "kind": "result",
                "index": 0,
                "support": "supports",
                "is_author_limitation": None,
                "reason": "kept",
            }
        ]
        stored = read_json(folder / "verify.json")
        stored["semantic"] = {"draft_sha256": draft_claims_sha256(draft), "items": items}
        write_json(folder / "verify.json", stored)
        self.assertEqual(run_verify("2401.00001"), 0)
        kept = read_json(folder / "verify.json")
        self.assertEqual(kept["semantic"]["items"], items)
        self.assertTrue(kept["passed"])
        draft["results"][0]["quote"] = "A different sentence."
        write_json(folder / "draft.json", draft)
        self.assertEqual(run_verify("2401.00001"), 1)
        dropped = read_json(folder / "verify.json")
        self.assertNotIn("semantic", dropped)
