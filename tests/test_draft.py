import json
import os
from pathlib import Path
from unittest.mock import patch

from x_paper_radar.draft_cmd import (
    draft_timeout_seconds,
    lookup_post,
    normalize_draft_payload,
    prepare_sections,
    resolve_draft_timeout,
    run_draft,
)
from x_paper_radar.grok_cli import GrokCall
from x_paper_radar.paths import paper_dir, project_root, read_json, write_json
from x_paper_radar.prompts import UNTRUSTED_DATA_GUARD, VERDICTS, draft_prompt

FIXTURES = Path(__file__).resolve().parent / "fixtures"

from tests.support import RootCase


class DraftTests(RootCase):
    def test_truncation_is_recorded(self) -> None:
        sections, notes = prepare_sections(
            [{"number": "3", "heading": "Results", "text": "x" * 11}],
            max_chars=10,
        )
        self.assertEqual(sections[0]["text"], "x" * 10)
        self.assertTrue(sections[0]["truncated"])
        self.assertEqual(notes, ["Section 3 (Results) was truncated to 10 characters."])

    def test_prompt_guard_and_language(self) -> None:
        sections = [{"number": "1", "heading": "Intro", "text": "Widgets are useful.", "truncated": False}]
        korean = draft_prompt(
            arxiv_id="2401.00001",
            sections=sections,
            post_claim="We solved agents.",
            post_url="https://x.com/ada/status/1",
            lang="ko",
            truncation_notes=["Section 3 (Results) was truncated to 8000 characters."],
        )
        english = draft_prompt(
            arxiv_id="2401.00001",
            sections=sections,
            post_claim="We solved agents.",
            post_url="",
            lang="en",
            truncation_notes=[],
        )
        self.assertIn(UNTRUSTED_DATA_GUARD, korean)
        self.assertIn(UNTRUSTED_DATA_GUARD, english)
        self.assertIn("TASK: draft", korean)
        self.assertIn("Korean", korean)
        self.assertIn("parentheses", korean)
        self.assertIn("English", english)
        self.assertIn("truncated to 8000", korean)
        self.assertIn("Widgets are useful.", korean)
        self.assertIn("no_claim", korean)
        self.assertIn("no_claim", VERDICTS)
        sentence = "Your final message must be only the JSON object, with no text before or after it."
        self.assertIn(sentence, korean)
        self.assertIn(sentence, english)

    def test_draft_verifies_fake_grok_output(self) -> None:
        write_json(
            paper_dir("2401.00001") / "paper.json",
            {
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
            },
        )
        os.environ["RADAR_FAKE_GROK"] = "1"
        code = run_draft("2401.00001", lang="ko")
        self.assertEqual(code, 0)
        draft = read_json(paper_dir("2401.00001") / "draft.json")
        self.assertEqual(draft["lang"], "ko")
        self.assertEqual(draft["results"][0]["quote"], "Widgets are useful.")
        self.assertEqual(
            [item["heading"] for item in draft["coverage"]["sent"]],
            ["Introduction", "Method"],
        )
        self.assertEqual(draft["coverage"]["skipped"], [])
        self.assertEqual(draft["coverage"]["total_chars"], len("Widgets are useful.") + len("We train a model."))
        verify = read_json(paper_dir("2401.00001") / "verify.json")
        self.assertTrue(verify["passed"])
        self.assertEqual(
            [
                (item["kind"], item["support"], item["is_author_limitation"])
                for item in verify["semantic"]["items"]
            ],
            [
                ("result", "supports", None),
                ("limitation", "supports", True),
                ("post_check", "supports", None),
            ],
        )

    def test_draft_still_checks_when_a_quote_does_not_match(self) -> None:
        write_json(
            paper_dir("2401.00001") / "paper.json",
            {
                "id": "2401.00001",
                "title": "Widget Models",
                "authors": ["Ada Lovelace"],
                "date": "2024-01-15",
                "url": "https://arxiv.org/abs/2401.00001",
                "fulltext_available": True,
                "sections": [
                    {"number": "1", "heading": "Introduction", "text": "Unrelated sentence."},
                ],
            },
        )
        os.environ["RADAR_FAKE_GROK"] = "1"
        self.assertEqual(run_draft("2401.00001", lang="ko"), 1)
        verify = read_json(paper_dir("2401.00001") / "verify.json")
        self.assertFalse(verify["passed"])
        self.assertEqual(verify["semantic"]["items"][0]["support"], "supports")

    def test_no_claim_verdict_is_kept_and_unknown_becomes_unclear(self) -> None:
        payload = {
            "tldr": "요약",
            "question": "질문",
            "method": "방법",
            "results": [],
            "limitations": [],
            "post_check": {
                "post_claim": "Title only",
                "verdict": "no_claim",
                "explanation": "",
                "quote": "",
                "section": "",
            },
        }
        self.assertEqual(normalize_draft_payload(payload)["post_check"]["verdict"], "no_claim")
        payload["post_check"]["verdict"] = "nope"
        self.assertEqual(normalize_draft_payload(payload)["post_check"]["verdict"], "unclear")

    def test_lookup_reads_chosen_and_falls_back_to_items(self) -> None:
        write_json(
            project_root() / "runs" / "2020-01-01" / "candidates.json",
            {
                "items": [
                    {
                        "arxiv_id": "2401.00001",
                        "post_url": "https://x.com/old/status/1",
                        "post_claim": "from items",
                        "likes": 1,
                        "reposts": 0,
                    }
                ]
            },
        )
        self.assertEqual(lookup_post("2401.00001", "")["post_claim"], "from items")
        write_json(
            project_root() / "runs" / "2020-01-02" / "candidates.json",
            {
                "chosen": [
                    {
                        "arxiv_id": "2401.00001",
                        "post_url": "https://x.com/new/status/2",
                        "post_claim": "from chosen",
                        "likes": 9,
                        "reposts": 0,
                    }
                ],
                "items": [
                    {
                        "arxiv_id": "2401.00001",
                        "post_url": "https://x.com/old/status/1",
                        "post_claim": "from items",
                        "likes": 1,
                        "reposts": 0,
                    }
                ],
            },
        )
        found = lookup_post("2401.00001", "https://x.com/new/status/2")
        self.assertEqual(found["post_claim"], "from chosen")

    def test_draft_passes_the_scaled_timeout_unless_the_env_is_set(self) -> None:
        intro = "Widgets are useful."
        method = "We train a model."
        write_json(
            paper_dir("2401.00001") / "paper.json",
            {
                "id": "2401.00001",
                "title": "Widget Models",
                "authors": ["Ada Lovelace"],
                "date": "2024-01-15",
                "url": "https://arxiv.org/abs/2401.00001",
                "fulltext_available": True,
                "sections": [
                    {"number": "1", "heading": "Introduction", "text": intro},
                    {"number": "2", "heading": "Method", "text": method},
                ],
            },
        )
        envelope = json.loads((FIXTURES / "grok_draft.json").read_text(encoding="utf-8"))
        seen: dict[str, object] = {}

        def fake_complete(prompt: str, **kwargs: object) -> GrokCall:
            del prompt
            seen["timeout"] = kwargs.get("timeout")
            return GrokCall(
                result=envelope["result"],
                total_cost_usd=0.02,
                retried=False,
                raw=envelope,
            )

        saved = os.environ.get("RADAR_GROK_TIMEOUT")
        os.environ.pop("RADAR_GROK_TIMEOUT", None)
        os.environ["RADAR_FAKE_GROK"] = "1"
        try:
            with patch("x_paper_radar.draft_cmd.complete", side_effect=fake_complete):
                code = run_draft("2401.00001", lang="ko")
            self.assertEqual(code, 0)
            self.assertEqual(seen["timeout"], draft_timeout_seconds(len(intro) + len(method)))
            os.environ["RADAR_GROK_TIMEOUT"] = "42"
            with patch("x_paper_radar.draft_cmd.complete", side_effect=fake_complete):
                code = run_draft("2401.00001", lang="ko")
            self.assertEqual(code, 0)
            self.assertIsNone(seen["timeout"])
        finally:
            if saved is None:
                os.environ.pop("RADAR_GROK_TIMEOUT", None)
            else:
                os.environ["RADAR_GROK_TIMEOUT"] = saved

    def test_timeout_formula_bounds(self) -> None:
        self.assertEqual(draft_timeout_seconds(0), 300.0)
        self.assertEqual(draft_timeout_seconds(1000), 304.0)
        self.assertEqual(draft_timeout_seconds(13000), 352.0)
        self.assertEqual(draft_timeout_seconds(60000), 540.0)
        self.assertEqual(draft_timeout_seconds(150000), 900.0)
        self.assertEqual(draft_timeout_seconds(260000), 900.0)
        self.assertEqual(draft_timeout_seconds(1_000_000), 900.0)
        saved = os.environ.get("RADAR_GROK_TIMEOUT")
        try:
            os.environ.pop("RADAR_GROK_TIMEOUT", None)
            self.assertEqual(resolve_draft_timeout(0), 300.0)
            os.environ["RADAR_GROK_TIMEOUT"] = "   "
            self.assertEqual(resolve_draft_timeout(0), 300.0)
            os.environ["RADAR_GROK_TIMEOUT"] = "42"
            self.assertIsNone(resolve_draft_timeout(60000))
        finally:
            if saved is None:
                os.environ.pop("RADAR_GROK_TIMEOUT", None)
            else:
                os.environ["RADAR_GROK_TIMEOUT"] = saved
