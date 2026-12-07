import unittest

from x_paper_radar.ids import as_int, base_arxiv_id, is_valid_arxiv_id, parse_count


class ArxivIdTests(unittest.TestCase):
    def test_accepts_ids_from_the_spec(self) -> None:
        for value in ("2401.1234", "2401.12345", "2401.12345v1", "2401.1234v10", " 2401.00001 "):
            self.assertTrue(is_valid_arxiv_id(value), value)

    def test_rejects_ids_outside_the_pattern(self) -> None:
        for value in (
            "",
            "2401.123",
            "2401.123456",
            "2401.12345v",
            "arxiv:2401.12345",
            "2401.12345v2 extra",
            "2401.12345/1",
            None,
            240112345,
        ):
            self.assertFalse(is_valid_arxiv_id(value), value)

    def test_base_id_strips_version(self) -> None:
        self.assertEqual(base_arxiv_id("2401.12345v12"), "2401.12345")
        self.assertEqual(base_arxiv_id("2401.12345"), "2401.12345")


class CountTests(unittest.TestCase):
    def test_parses_display_counts(self) -> None:
        cases = {"1.2K": 1200, "1.2k": 1200, "3M": 3000000, "12,345": 12345, " 410 ": 410, 7: 7, 7.9: 7, "0": 0}
        for value, expected in cases.items():
            self.assertEqual(parse_count(value), expected, value)

    def test_only_proper_thousands_grouping_is_read(self) -> None:
        # review 3 item 7
        for value in ("1,00", "12,34,567", "1,2K", ",100", "1,0000", "1,000,", "1,000.5", "1 000"):
            self.assertIsNone(parse_count(value), value)
        self.assertEqual(parse_count("1,000"), 1000)
        self.assertEqual(parse_count("1,234,567"), 1234567)
        self.assertEqual(parse_count("999"), 999)

    def test_k_and_m_fractions_are_exact_integers(self) -> None:
        cases = {"1.1K": 1100, "4.35K": 4350, "1.15M": 1150000, "0.0015M": 1500, "2.675K": 2675, "1.0K": 1000}
        for value, expected in cases.items():
            self.assertEqual(parse_count(value), expected, value)
        self.assertIsNone(parse_count("2.5555K"))

    def test_overlong_or_non_ascii_numbers_are_unreadable(self) -> None:
        for value in ("9" * 30, "1" + "0" * 20 + "K", 10**30, 1e300, "\u0663\u0664", "1e5"):
            self.assertIsNone(parse_count(value), value)

    def test_negative_or_unreadable_is_none(self) -> None:
        for value in (-1, "-5", "lots", "", None, True, "1.2.3K", float("nan"), float("inf"), [1]):
            self.assertIsNone(parse_count(value), value)

    def test_as_int_reads_display_counts_and_floors_unknown_to_zero(self) -> None:
        self.assertEqual(as_int("1.2K"), 1200)
        self.assertEqual(as_int("lots"), 0)
        self.assertEqual(as_int(-3), 0)
