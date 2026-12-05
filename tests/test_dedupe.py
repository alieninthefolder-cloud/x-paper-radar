import unittest

from x_paper_radar.find_cmd import select_candidates


def _item(arxiv_id: str, likes: int, reposts: int, claim: str = "claim") -> dict:
    return {
        "post_url": f"https://x.com/{arxiv_id}",
        "author_handle": "someone",
        "posted_at": "2026-12-05T00:00:00Z",
        "arxiv_id": arxiv_id,
        "post_claim": claim,
        "likes": likes,
        "reposts": reposts,
    }


class DedupeTests(unittest.TestCase):
    def test_drops_invalid_ids_and_keeps_the_most_engaged_post(self) -> None:
        chosen = select_candidates(
            [
                _item("2401.00001", 1, 1, "low"),
                _item("not-an-id", 100, 100, "bad"),
                _item("2401.00001", 5, 0, "high"),
                _item("2401.123", 9, 9, "too short"),
                _item("2401.00002v3", 0, 2, "other"),
            ],
            limit=10,
        )
        self.assertEqual([item["arxiv_id"] for item in chosen], ["2401.00001", "2401.00002v3"])
        self.assertEqual(chosen[0]["post_claim"], "high")
        self.assertEqual(chosen[0]["likes"], 5)

    def test_same_engagement_keeps_the_first_post(self) -> None:
        chosen = select_candidates(
            [
                _item("2401.00001", 2, 0, "first"),
                _item("2401.00001", 1, 1, "second"),
            ],
            limit=10,
        )
        self.assertEqual(len(chosen), 1)
        self.assertEqual(chosen[0]["post_claim"], "first")

    def test_version_suffix_is_a_different_id(self) -> None:
        chosen = select_candidates(
            [
                _item("2401.00001", 1, 0, "base"),
                _item("2401.00001v2", 9, 0, "version"),
            ],
            limit=10,
        )
        self.assertEqual(
            [item["arxiv_id"] for item in chosen],
            ["2401.00001v2", "2401.00001"],
        )

    def test_limit_applies_after_dedupe(self) -> None:
        chosen = select_candidates(
            [
                _item("2401.00001", 1, 0),
                _item("2401.00002", 3, 0),
                _item("2401.00003", 2, 0),
            ],
            limit=2,
        )
        self.assertEqual([item["arxiv_id"] for item in chosen], ["2401.00002", "2401.00003"])

    def test_string_counts_are_coerced(self) -> None:
        raw = _item("2401.00001", 0, 0)
        raw["likes"] = "4"
        raw["reposts"] = "1"
        chosen = select_candidates([raw], limit=10)
        self.assertEqual(chosen[0]["likes"], 4)
        self.assertEqual(chosen[0]["reposts"], 1)
