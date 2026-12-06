import unittest

from x_paper_radar.draft_cmd import coverage_line, key_numbers, select_sections


def _section(number: str, heading: str, text: str) -> dict:
    return {"number": number, "heading": heading, "text": text}


class SectionSelectionTests(unittest.TestCase):
    def test_key_numbers_ignore_single_digits(self) -> None:
        self.assertEqual(key_numbers("section 1 and item 3"), [])
        self.assertEqual(key_numbers(""), [])
        self.assertEqual(
            key_numbers("an 87-section paper beat 1.53x and used 1,000 rows"),
            ["87", "1.53", "1,000"],
        )

    def test_keeps_core_headings(self) -> None:
        headings = (
            "Abstract",
            "Introduction",
            "Method",
            "Methods",
            "Methodology",
            "Approach",
            "Approaches",
            "Results",
            "Experimental Results",
            "Experiments",
            "Evaluation",
            "Discussion",
            "Limitation",
            "Limitations",
            "Conclusion",
            "Conclusions",
        )
        for heading in headings:
            prepared, _, _ = select_sections([_section("4", heading, "x")], "")
            self.assertEqual([item["heading"] for item in prepared], [heading], heading)

    def test_section_number_1_is_intro_and_12_is_not(self) -> None:
        prepared, _, _ = select_sections([_section("1", "Preliminaries", "x")], "")
        self.assertEqual(len(prepared), 1)
        prepared, _, _ = select_sections([_section("1.2", "Setup", "x")], "")
        self.assertEqual(len(prepared), 1)
        _, _, coverage = select_sections([_section("12", "Preliminaries", "x")], "")
        self.assertEqual(coverage["skipped"][0]["reason"], "not_selected")

    def test_skips_references_acknowledgments_and_appendices_unless_full(self) -> None:
        sections = [
            _section("", "References", "r"),
            _section("", "Bibliography", "b"),
            _section("", "Acknowledgments", "a"),
            _section("", "Acknowledgements", "a"),
            _section("", "Acknowledgment", "a"),
            _section("A", "Proofs", "p"),
            _section("B.1", "More Results", "p"),
            _section("", "Appendix", "p"),
            _section("A", "Introduction", "still an appendix"),
        ]
        _, _, coverage = select_sections(sections, "gain of 12.5")
        self.assertEqual(
            [item["reason"] for item in coverage["skipped"]],
            [
                "references",
                "references",
                "acknowledgments",
                "acknowledgments",
                "acknowledgments",
                "appendix",
                "appendix",
                "appendix",
                "appendix",
            ],
        )
        prepared, _, full_coverage = select_sections(sections, "", full=True)
        self.assertEqual(len(prepared), len(sections))
        self.assertEqual(full_coverage["skipped"], [])

    def test_key_number_pulls_a_non_core_section_and_not_an_appendix(self) -> None:
        sections = [
            _section("2", "Related Work", "The gain is 12.5 points."),
            _section("9", "References", "See 12.5 in another paper."),
            _section("A", "Extra", "The gain is 12.5 points."),
            _section("5", "Background", "No figures here."),
        ]
        prepared, _, coverage = select_sections(sections, "accuracy improved by 12.5")
        self.assertEqual([item["heading"] for item in prepared], ["Related Work"])
        reasons = {item["heading"]: item["reason"] for item in coverage["skipped"]}
        self.assertEqual(reasons["References"], "references")
        self.assertEqual(reasons["Extra"], "appendix")
        self.assertEqual(reasons["Background"], "not_selected")

    def test_a_single_digit_does_not_select_a_section(self) -> None:
        prepared, _, coverage = select_sections(
            [_section("2", "Related Work", "See item 3.")],
            "version 3",
        )
        self.assertEqual(prepared, [])
        self.assertEqual(coverage["skipped"][0]["reason"], "not_selected")

    def test_comma_number_matches_literally(self) -> None:
        prepared, _, _ = select_sections(
            [_section("2", "Related Work", "We used 1,000 examples.")],
            "trained on 1,000 examples",
        )
        self.assertEqual([item["heading"] for item in prepared], ["Related Work"])

    def test_ignores_non_dict_sections(self) -> None:
        prepared, _, _ = select_sections(["nope", _section("", "Abstract", "a")], "")
        self.assertEqual([item["heading"] for item in prepared], ["Abstract"])


class BudgetTests(unittest.TestCase):
    def test_per_section_cap_stays_8000(self) -> None:
        prepared, notes, coverage = select_sections(
            [_section("3", "Results", "x" * 9000)],
            "",
            max_chars=60000,
            per_section_chars=8000,
        )
        self.assertEqual(prepared[0]["text"], "x" * 8000)
        self.assertTrue(prepared[0]["truncated"])
        self.assertEqual(notes, ["Section 3 (Results) was truncated to 8000 characters."])
        self.assertEqual(coverage["total_chars"], 8000)
        self.assertEqual(coverage["truncated"][0]["chars"], 8000)
        self.assertEqual(coverage["max_chars"], 60000)

    def test_higher_priority_section_wins_a_tight_budget(self) -> None:
        prepared, _, coverage = select_sections(
            [
                _section("4", "Results", "R" * 100),
                _section("", "Abstract", "A" * 40),
            ],
            "",
            max_chars=40,
            per_section_chars=8000,
        )
        self.assertEqual([item["heading"] for item in prepared], ["Abstract"])
        self.assertEqual(prepared[0]["text"], "A" * 40)
        self.assertFalse(prepared[0]["truncated"])
        self.assertEqual(coverage["skipped"][0]["heading"], "Results")
        self.assertEqual(coverage["skipped"][0]["reason"], "budget")

    def test_budget_truncates_the_next_section(self) -> None:
        prepared, notes, coverage = select_sections(
            [
                _section("", "Abstract", "A" * 100),
                _section("1", "Introduction", "B" * 100),
            ],
            "",
            max_chars=150,
            per_section_chars=8000,
        )
        self.assertEqual(prepared[0]["text"], "A" * 100)
        self.assertFalse(prepared[0]["truncated"])
        self.assertEqual(prepared[1]["text"], "B" * 50)
        self.assertTrue(prepared[1]["truncated"])
        self.assertEqual(coverage["total_chars"], 150)
        self.assertEqual(notes, ["Section 1 (Introduction) was truncated to 50 characters."])
        self.assertEqual(coverage["truncated"][0]["heading"], "Introduction")

    def test_zero_budget_skips_every_section(self) -> None:
        prepared, _, coverage = select_sections(
            [_section("", "Abstract", "hello")],
            "",
            max_chars=0,
        )
        self.assertEqual(prepared, [])
        self.assertEqual(coverage["skipped"][0]["reason"], "budget")
        self.assertEqual(coverage["total_chars"], 0)

    def test_full_mode_still_obeys_the_budget(self) -> None:
        prepared, _, coverage = select_sections(
            [_section("", "References", "r" * 10)],
            "",
            full=True,
            max_chars=4,
            per_section_chars=8000,
        )
        self.assertEqual(prepared[0]["text"], "rrrr")
        self.assertTrue(prepared[0]["truncated"])
        self.assertEqual(coverage["skipped"], [])

    def test_coverage_line(self) -> None:
        line = coverage_line({"sent": [1, 2], "skipped": [1], "truncated": [], "total_chars": 15})
        self.assertEqual(line, "coverage: sent 2, skipped 1, truncated 0, chars 15")
