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

    def test_negative_or_unreadable_is_none(self) -> None:
        for value in (-1, "-5", "lots", "", None, True, "1.2.3K", float("nan"), float("inf"), [1]):
            self.assertIsNone(parse_count(value), value)

    def test_as_int_reads_display_counts_and_floors_unknown_to_zero(self) -> None:
        self.assertEqual(as_int("1.2K"), 1200)
        self.assertEqual(as_int("lots"), 0)
        self.assertEqual(as_int(-3), 0)
