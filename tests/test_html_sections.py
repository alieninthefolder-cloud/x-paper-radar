import unittest
from pathlib import Path

from x_paper_radar.html_text import parse_abs_html, parse_paper_html

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class HtmlSectionTests(unittest.TestCase):
    def test_html_becomes_sections(self) -> None:
        html = (FIXTURES / "paper.html").read_text(encoding="utf-8")
        sections = parse_paper_html(html)
        by_heading = {section["heading"]: section for section in sections}
        self.assertEqual(
            [section["number"] for section in sections],
            ["", "1", "1.1", "2"],
        )
        self.assertEqual(by_heading["Abstract"]["text"], "This paper studies widgets.")
        self.assertEqual(
            by_heading["Introduction"]["text"],
            "Widgets are useful. AT&T widgets count.",
        )
        self.assertNotIn("Prior work exists.", by_heading["Introduction"]["text"])
        self.assertEqual(
            by_heading["Background"]["text"],
            "Prior work exists. Energy is E = mc^2.",
        )
        self.assertEqual(by_heading["Method"]["number"], "2")
        self.assertEqual(by_heading["Method"]["text"], "We train a model.")
        joined = "\n".join(section["text"] for section in sections)
        headings = "\n".join(section["heading"] for section in sections)
        for marker in (
            "IGNORE_THIS_SCRIPT",
            "IGNORE_THIS_STYLE",
            "OUTSIDE_NAV",
            "OUTSIDE_FOOTER",
            "LEAK_BEFORE",
            "Ada Lovelace",
            "Demo Paper Title",
        ):
            self.assertNotIn(marker, joined)
            self.assertNotIn(marker, headings)

    def test_abs_page_metadata(self) -> None:
        html = (FIXTURES / "abs.html").read_text(encoding="utf-8")
        meta = parse_abs_html(html)
        self.assertEqual(meta.title, "Widget Models")
        self.assertEqual(meta.authors, ["Ada Lovelace", "Grace Hopper"])
        self.assertEqual(meta.date, "2024-01-15")
        self.assertEqual(meta.abstract, "This paper studies widgets.")
