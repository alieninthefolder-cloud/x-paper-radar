import os

from x_paper_radar.draft_cmd import prepare_sections, run_draft
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.prompts import UNTRUSTED_DATA_GUARD, draft_prompt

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
        verify = read_json(paper_dir("2401.00001") / "verify.json")
        self.assertTrue(verify["passed"])
