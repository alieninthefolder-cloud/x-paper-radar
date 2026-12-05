import unittest

from x_paper_radar.normalize import best_fuzzy_ratio, match_quote, normalize_text


class NormalizeTests(unittest.TestCase):
    def test_nfkc_quotes_dashes_whitespace_and_case(self) -> None:
        paper = 'The model says "hello-world" today.'
        quote = "The  model says \u201chello\u2014world\u201d TODAY."
        self.assertEqual(normalize_text(paper), normalize_text(quote))
        self.assertEqual(normalize_text("\ufb01le"), "file")
        self.assertEqual(normalize_text("A\u00a0B"), "a b")
        found = match_quote(quote, paper)
        self.assertEqual(found.status, "PASS")
        self.assertEqual(found.reason, "exact")
        self.assertEqual(found.ratio, 1.0)

    def test_fuzzy_threshold(self) -> None:
        exact_window = "a" * 100
        near = "a" * 92 + "b" * 8
        far = "a" * 91 + "b" * 9
        boundary = match_quote(near, exact_window)
        self.assertEqual(boundary.status, "PASS")
        self.assertEqual(boundary.reason, "fuzzy")
        self.assertAlmostEqual(boundary.ratio or 0, 0.92, places=6)
        slid = match_quote(near, "zz" + exact_window + "yy")
        self.assertEqual(slid.status, "PASS")
        self.assertEqual(slid.reason, "fuzzy")
        self.assertGreaterEqual(slid.ratio or 0, 0.92)
        below = match_quote(far, exact_window)
        self.assertEqual(below.status, "FAIL")
        self.assertEqual(below.reason, "below_threshold")
        self.assertLess(below.ratio or 1, 0.92)
        self.assertEqual(best_fuzzy_ratio(exact_window, exact_window), 1.0)

    def test_unrelated_quote_fails(self) -> None:
        found = match_quote(
            "banana boats sail at dawn",
            "The widget model reaches ninety percent accuracy on the held-out set.",
        )
        self.assertEqual(found.status, "FAIL")
        self.assertLess(found.ratio or 1, 0.92)

    def test_latex_times_matches_unicode_quote(self) -> None:
        paper = "speedups of 1.53\\times and 1.18\\times on the benchmark"
        quote = "1.53× and 1.18×"
        self.assertEqual(
            normalize_text("1.53\\times and 1.18\\times"),
            normalize_text(quote),
        )
        found = match_quote(quote, paper)
        self.assertEqual(found.status, "PASS")
        self.assertEqual(found.reason, "exact")
        self.assertEqual(found.ratio, 1.0)

    def test_latex_tokens_wrappers_and_math_delimiters(self) -> None:
        pairs = (
            ("\\pm", "±"),
            ("\\leq", "≤"),
            ("\\le", "≤"),
            ("\\geq", "≥"),
            ("\\ge", "≥"),
            ("\\approx", "≈"),
            ("\\sim", "~"),
            ("\\cdot", "·"),
            ("\\%", "%"),
            ("a\\,b", "a b"),
            ("$1.53\\times$", "1.53×"),
            ("\\mathrm{1.53\\times}", "1.53×"),
            ("\\text{and}", "and"),
            ("\\mathrm{\\text{kg}}", "kg"),
        )
        for latex, unicode_form in pairs:
            with self.subTest(latex=latex):
                self.assertEqual(normalize_text(latex), normalize_text(unicode_form))
        self.assertEqual(normalize_text("\\leq"), "≤")
        self.assertNotEqual(normalize_text("\\leq"), "≤q")

    def test_empty_quote_fails(self) -> None:
        found = match_quote("   ", "Widgets are useful.")
        self.assertEqual(found.status, "FAIL")
        self.assertEqual(found.reason, "empty_quote")
        self.assertIsNone(found.ratio)
