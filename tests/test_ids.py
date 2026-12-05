import unittest

from x_paper_radar.ids import base_arxiv_id, is_valid_arxiv_id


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
