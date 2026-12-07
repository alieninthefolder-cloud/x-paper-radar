import http.client
import json
import os
import unittest
from pathlib import Path

from x_paper_radar.cli import main
from x_paper_radar.trace_cmd import normalize_trace
from x_paper_radar.xcheck_cmd import read_post, status_parts

from tests.support import RootCase

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "x"


def _candidate(status_id: str, handle: str, **overrides: object) -> dict:
    item = {
        "post_url": f"https://x.com/{handle}/status/{status_id}",
        "author_handle": handle,
        "posted_at": "2026-12-05T07:12:00Z",
        "arxiv_id": "2401.00001",
        "post_claim": "We cut agent cost by 27.7% and raised scores by 1.7 points.",
        "likes": 400,
    }
    item.update(overrides)
    return item


class XcheckTests(RootCase):
    def setUp(self) -> None:
        super().setUp()
        self._saved_fixtures = os.environ.get("RADAR_X_FIXTURES")
        os.environ["RADAR_X_FIXTURES"] = str(FIXTURES)

    def tearDown(self) -> None:
        if self._saved_fixtures is None:
            os.environ.pop("RADAR_X_FIXTURES", None)
        else:
            os.environ["RADAR_X_FIXTURES"] = self._saved_fixtures
        super().tearDown()

    def _check_candidates(self, chosen: list[dict]) -> tuple[int, list[dict]]:
        path = self.root / "candidates.json"
        path.write_text(json.dumps({"chosen": chosen}), encoding="utf-8")
        code = main(["xcheck", "--candidates", str(path)])
        return code, json.loads(path.read_text(encoding="utf-8"))["chosen"]

    def _statuses(self, rows: list[dict]) -> list[str]:
        return [row["xcheck"]["status"] for row in rows]

    def test_matching_candidate_passes(self) -> None:
        code, rows = self._check_candidates([_candidate("1001", "ada")])
        self.assertEqual(code, 0)
        self.assertEqual(self._statuses(rows), ["pass"])
        self.assertEqual(rows[0]["xcheck"]["source"], "fxtwitter")

    def test_each_wrong_field_fails_the_row(self) -> None:
        cases = {
            "handle": {"author_handle": "mallory"},
            "date": {"posted_at": "2026-11-20"},
            "likes": {"likes": 600},
            "quote": {"post_claim": "This doubles benchmark scores."},
        }
        for field, overrides in cases.items():
            with self.subTest(field=field):
                code, rows = self._check_candidates([_candidate("1001", "ada", **overrides)])
                self.assertEqual(code, 1)
                self.assertEqual(self._statuses(rows), ["fail"])
                self.assertIs(rows[0]["xcheck"]["fields"][field]["ok"], False)

    def test_like_tolerance_allows_a_five_percent_drop_and_any_growth(self) -> None:
        # live count is 410
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", likes=431),
                _candidate("1001", "ada", likes=432),
                _candidate("1001", "ada", likes=10),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "fail", "pass"])

    def test_date_allows_one_day_either_side(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="2026-12-06"),
                _candidate("1001", "ada", posted_at="2026-12-07"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "fail"])

    def test_truncated_text_leaves_a_missing_quote_unavailable(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1002", "grace", likes=700, post_claim="A co-discovery pattern & a cheap proxy evaluator."),
                _candidate("1002", "grace", likes=700, post_claim="A sentence from the hidden end of the post."),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "unavailable"])
        self.assertEqual(rows[0]["xcheck"]["source"], "syndication")

    def test_unreadable_post_is_unavailable_and_not_a_failure(self) -> None:
        code, rows = self._check_candidates([_candidate("1003", "ada")])
        self.assertEqual(code, 0)
        self.assertEqual(self._statuses(rows), ["unavailable"])
        self.assertIn("HTTP 404", rows[0]["xcheck"]["reason"])

    def test_trace_rows_get_verified_only_when_the_post_matches(self) -> None:
        folder = self.root / "papers" / "2401.00001"
        folder.mkdir(parents=True)
        row = {"stage": "author", "source": "@ada", "date": "2026-12-05", "phrase": "raised scores by 1.7 points", "verified": False}
        trace = {
            "term": "cost",
            "definitions": [],
            "spread": [
                {**row, "url": "https://x.com/ada/status/1001?s=20"},
                {**row, "url": "https://x.com/ada/status/1001", "phrase": "cost is gone"},
                {**row, "stage": "news", "source": "Daily", "url": "https://example.com/a"},
            ],
        }
        (folder / "trace.json").write_text(json.dumps(trace), encoding="utf-8")
        code = main(["xcheck", "2401.00001"])
        self.assertEqual(code, 1)
        spread = json.loads((folder / "trace.json").read_text(encoding="utf-8"))["spread"]
        self.assertEqual([item["verified"] for item in spread], [True, False, False])
        self.assertNotIn("xcheck", spread[2])
        reprocessed = normalize_trace({"term": "cost", "spread": spread}, {})
        self.assertEqual([item["verified"] for item in reprocessed["spread"]], [True, False, False])

    def test_an_i_status_url_does_not_claim_the_handle_i(self) -> None:
        _, rows = self._check_candidates([_candidate("1001", "ada", post_url="https://x.com/i/status/1001")])
        self.assertEqual(self._statuses(rows), ["pass"])

    def test_a_changed_number_fails_even_when_the_wording_is_close(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", post_claim="We cut agent cost by 72.7% and raised scores by 7.1 points."),
                _candidate("1001", "ada", post_claim="raised scores by 1.8 points"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["fail", "fail"])

    def test_common_written_dates_are_read(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="Dec 5, 2026"),
                _candidate("1001", "ada", posted_at="5 December 2026"),
                _candidate("1001", "ada", posted_at="Nov 5, 2026"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "pass", "fail"])

    def test_swapped_numbers_are_near_not_pass(self) -> None:
        # item 3: Aside's repro, ratio 0.9683 used to pass
        code, rows = self._check_candidates(
            [_candidate("1004", "ada", post_claim="정확도는 10% 올랐고 점수는 20점 올랐다.")]
        )
        self.assertEqual(code, 0)
        self.assertEqual(self._statuses(rows), ["near"])
        self.assertEqual(rows[0]["xcheck"]["fields"]["quote"]["ok"], "near")

    def test_only_an_exact_normalized_substring_passes(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", post_claim="RAISED  scores by 1.7 points"),
                _candidate("1001", "ada", post_claim="We cut agent cost by 27.7% and raised score by 1.7 points."),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "near"])

    def test_near_trace_row_is_not_verified(self) -> None:
        folder = self.root / "papers" / "2401.00001"
        folder.mkdir(parents=True)
        row = {"stage": "author", "source": "@ada", "date": "2026-12-05", "url": "https://x.com/ada/status/1004"}
        trace = {"term": "t", "spread": [{**row, "phrase": "정확도는 10% 올랐고 점수는 20점 올랐다."}]}
        (folder / "trace.json").write_text(json.dumps(trace), encoding="utf-8")
        main(["xcheck", "2401.00001"])
        spread = json.loads((folder / "trace.json").read_text(encoding="utf-8"))["spread"]
        self.assertEqual(spread[0]["xcheck"]["status"], "near")
        self.assertIs(spread[0]["verified"], False)

    def test_thousands_commas_and_t_co_links_do_not_matter(self) -> None:
        # item 9, review 3 item 5: only t.co links are dropped
        _, rows = self._check_candidates(
            [
                _candidate("1004", "ada", post_claim="비용은 1000달러였다."),
                _candidate("1004", "ada", post_claim="비용은 1,000달러였다. https://t.co/zzz"),
                _candidate("1001", "ada", post_claim="raised scores by 1.7 points. Paper: https://t.co/xyz789"),
                _candidate("1001", "ada", post_claim="by 1,7 points"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "pass", "pass", "fail"])

    def test_other_urls_stay_in_the_comparison(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1005", "ada", post_claim="Code: https://github.com/ada/radar"),
                _candidate("1005", "ada", post_claim="Code: https://github.com/mallory/radar"),
                _candidate("1004", "ada", post_claim="비용은 1,000달러였다. https://arxiv.org/abs/2401.00001"),
            ]
        )
        self.assertEqual(self._statuses(rows)[0], "pass")
        self.assertNotEqual(self._statuses(rows)[1], "pass")
        self.assertNotEqual(self._statuses(rows)[2], "pass")

    def test_an_exact_match_cut_inside_a_number_is_near(self) -> None:
        # review 3 item 4
        claims = {
            "rose 10": "near",
            "1.7": "near",
            "1.7 to 11.7 points": "near",
            "rose 100": "pass",
            "rose 100%": "pass",
            "-1.7": "pass",
            "from -1.7 to 11.7 points": "pass",
            "11.7 points": "pass",
            "1.7 points": "near",
        }
        _, rows = self._check_candidates([_candidate("1005", "ada", post_claim=claim) for claim in claims])
        self.assertEqual(dict(zip(claims, self._statuses(rows))), claims)
        self.assertEqual(rows[0]["xcheck"]["fields"]["quote"]["match"], "boundary")

    def test_one_clean_occurrence_is_enough(self) -> None:
        _, rows = self._check_candidates([_candidate("1001", "ada", post_claim="1.7 points")])
        self.assertEqual(self._statuses(rows), ["pass"])

    def test_rfc_2822_dates_parse(self) -> None:
        # item 4: the posted_at format seen in the Mac run (post is 2026-12-05 07:12 UTC)
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 GMT"),
                _candidate("1001", "ada", posted_at="Fri, 04 Dec 2026 19:21:03 GMT"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "fail"])
        self.assertEqual(rows[1]["xcheck"]["fields"]["date"]["claimed_day"], "2026-12-04")

    def test_dates_with_a_zone_compare_the_exact_utc_day(self) -> None:
        # item 6: slack of one day only for dates without a zone
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="2026-12-06T01:00:00+09:00"),
                _candidate("1001", "ada", posted_at="2026-12-06T10:00:00Z"),
                _candidate("1001", "ada", posted_at="Sun, 06 Dec 2026 01:00:00 +0900"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 04:21:03 +0900"),
                _candidate("1001", "ada", posted_at="2026-12-06"),
                _candidate("1001", "ada", posted_at="2026-12-06T10:00:00"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "fail", "pass", "fail", "pass", "pass"])

    def test_trailing_text_and_unknown_zones_fail_the_date(self) -> None:
        # review 3 item 6: post is 2026-12-05 07:12 UTC
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 GMT"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 EST"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 GMT and more"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 XYZ"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00 -0000"),
                _candidate("1001", "ada", posted_at="Sat, 05 Dec 2026 07:12:00"),
                _candidate("1001", "ada", posted_at="2026-12-05T07:12:00Z extra"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "pass", "fail", "fail", "fail", "fail", "fail"])
        self.assertIsNone(rows[3]["xcheck"]["fields"]["date"]["claimed_day"])

    def test_a_date_that_overflows_on_conversion_fails_only_that_row(self) -> None:
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", posted_at="9999-12-31T23:59:59-23:59"),
                _candidate("1001", "ada", posted_at="Fri, 31 Dec 9999 23:59:59 -2359"),
                _candidate("1001", "ada"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["fail", "fail", "pass"])
        self.assertIs(rows[0]["xcheck"]["fields"]["date"]["ok"], False)

    def test_the_whole_date_string_must_parse(self) -> None:
        _, rows = self._check_candidates([_candidate("1001", "ada", posted_at="2026-12-05 sometime")])
        self.assertEqual(self._statuses(rows), ["fail"])
        self.assertIsNone(rows[0]["xcheck"]["fields"]["date"]["claimed_day"])

    def test_a_missing_handle_value_is_not_the_name_none(self) -> None:
        # item 7: Aside's repro, author_handle None used to become "None" and FAIL
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", author_handle=None),
                _candidate("1001", "ada", author_handle=""),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "pass"])
        self.assertEqual(rows[0]["xcheck"]["fields"]["handle"]["claimed"], ["ada"])

    def test_no_handle_to_compare_is_unavailable(self) -> None:
        _, rows = self._check_candidates(
            [_candidate("1001", "ada", author_handle=None, post_url="https://x.com/i/status/1001")]
        )
        self.assertEqual(self._statuses(rows), ["unavailable"])
        self.assertIsNone(rows[0]["xcheck"]["fields"]["handle"]["ok"])

    def test_a_trace_source_without_at_is_a_display_name_and_is_not_compared(self) -> None:
        # review 3 item 10
        folder = self.root / "papers" / "2401.00001"
        folder.mkdir(parents=True)
        row = {"stage": "author", "date": "2026-12-05", "phrase": "raised scores by 1.7 points"}
        trace = {
            "term": "t",
            "spread": [
                {**row, "source": "ada", "url": "https://x.com/i/status/1001"},
                {**row, "source": "@mallory", "url": "https://x.com/i/status/1001"},
                {**row, "source": "mallory", "url": "https://x.com/ada/status/1001"},
                {**row, "source": "@Ada", "url": "https://x.com/i/status/1001"},
            ],
        }
        (folder / "trace.json").write_text(json.dumps(trace), encoding="utf-8")
        main(["xcheck", "2401.00001"])
        spread = json.loads((folder / "trace.json").read_text(encoding="utf-8"))["spread"]
        self.assertEqual([item["xcheck"]["status"] for item in spread], ["unavailable", "fail", "pass", "pass"])

    def test_like_strings_use_the_shared_count_parser(self) -> None:
        # item 8: live count is 410
        _, rows = self._check_candidates(
            [
                _candidate("1001", "ada", likes="0.4K"),
                _candidate("1001", "ada", likes="1.2K"),
                _candidate("1001", "ada", likes="1,000"),
                _candidate("1001", "ada", likes=-5),
                _candidate("1001", "ada", likes="lots"),
            ]
        )
        self.assertEqual(self._statuses(rows), ["pass", "fail", "fail", "unavailable", "unavailable"])
        self.assertEqual(rows[1]["xcheck"]["fields"]["likes"]["claimed"], 1200)

    def test_a_reprocessed_row_that_changed_loses_its_pass(self) -> None:
        # item 10: the pass is tied to the url, handles, date and quote it checked
        folder = self.root / "papers" / "2401.00001"
        folder.mkdir(parents=True)
        row = {"stage": "author", "source": "@ada", "date": "2026-12-05", "phrase": "raised scores by 1.7 points", "url": "https://x.com/ada/status/1001"}
        (folder / "trace.json").write_text(json.dumps({"term": "t", "spread": [row]}), encoding="utf-8")
        main(["xcheck", "2401.00001"])
        checked = json.loads((folder / "trace.json").read_text(encoding="utf-8"))["spread"][0]
        self.assertTrue(checked["verified"])
        self.assertEqual(len(checked["xcheck"]["fingerprint"]), 64)
        edits = [
            {"phrase": "raised scores by 9.9 points"},
            {"url": "https://x.com/ada/status/1004"},
            {"date": "2026-12-04"},
            {"source": "@mallory"},
            {"source": "ada"},  # review 3 item 10: the source text is part of the fingerprint
        ]
        unchanged = normalize_trace({"term": "t", "spread": [dict(checked)]}, {})["spread"]
        self.assertEqual([item["verified"] for item in unchanged if item.get("stage") == "author"], [True])
        for edit in edits:
            with self.subTest(edit=edit):
                spread = normalize_trace({"term": "t", "spread": [{**checked, **edit}]}, {})["spread"]
                self.assertEqual([item["verified"] for item in spread if item.get("stage") == "author"], [False])
        legacy = {**checked, "xcheck": {**checked["xcheck"]}}
        del legacy["xcheck"]["fingerprint"]
        spread = normalize_trace({"term": "t", "spread": [legacy]}, {})["spread"]
        self.assertEqual([item["verified"] for item in spread if item.get("stage") == "author"], [False])

    def test_items_file_is_updated_in_place_without_a_new_key(self) -> None:
        # item 1: draft reads "items" when there is no "chosen" list
        path = self.root / "candidates.json"
        path.write_text(json.dumps({"items": [_candidate("1001", "ada")]}), encoding="utf-8")
        main(["xcheck", "--candidates", str(path)])
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(sorted(document), ["items"])
        self.assertEqual(self._statuses(document["items"]), ["pass"])

    def test_chosen_file_gets_no_items_key(self) -> None:
        path = self.root / "candidates.json"
        path.write_text(json.dumps({"chosen": [_candidate("1001", "ada")], "rejected": []}), encoding="utf-8")
        main(["xcheck", "--candidates", str(path)])
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(sorted(document), ["chosen", "rejected"])
        self.assertEqual(self._statuses(document["chosen"]), ["pass"])

    def test_needs_exactly_one_target(self) -> None:
        self.assertEqual(main(["xcheck"]), 1)
        self.assertEqual(main(["xcheck", "2401.00001", "--candidates"]), 1)


def _fx_body(status_id: str, **tweet: object) -> str:
    base = {"id": status_id, "text": "hello", "author": {"screen_name": "ada"}, "likes": 5, "created_timestamp": 1796454720}
    base.update(tweet)
    return json.dumps({"tweet": base})


def _syn_body(status_id: str) -> str:
    return json.dumps(
        {"id_str": status_id, "favorite_count": 6, "created_at": "2026-12-05T04:32:32.000Z", "text": "hello", "user": {"screen_name": "ada"}}
    )


class ReaderTests(unittest.TestCase):
    def test_status_id_must_end_at_a_boundary(self) -> None:
        # item 11
        self.assertIsNone(status_parts("https://x.com/ada/status/1001bogus"))
        self.assertIsNone(status_parts("https://x.com/ada/status/1001_2"))
        for url in (
            "https://x.com/ada/status/1001",
            "https://x.com/ada/status/1001?s=20",
            "https://x.com/ada/status/1001/photo/1",
            "https://x.com/ada/status/1001#m",
        ):
            self.assertEqual(status_parts(url), ("ada", "1001"), url)

    def test_a_reply_for_another_post_moves_to_the_next_reader(self) -> None:
        def get(url: str) -> tuple[int, str]:
            return (200, _fx_body("9999")) if "fxtwitter" in url else (200, _syn_body("1001"))

        post, _ = read_post("1001", get)
        self.assertEqual(post.source, "syndication")

        def wrong_everywhere(url: str) -> tuple[int, str]:
            return (200, _fx_body("9999")) if "fxtwitter" in url else (200, _syn_body("9999"))

        post, reason = read_post("1001", wrong_everywhere)
        self.assertIsNone(post)
        self.assertIn("9999", reason)

    def test_a_parse_error_fails_only_that_reader(self) -> None:
        # item 12: a huge timestamp raises OverflowError in datetime.fromtimestamp
        def get(url: str) -> tuple[int, str]:
            return (200, _fx_body("1001", created_timestamp=10**20)) if "fxtwitter" in url else (200, _syn_body("1001"))

        post, _ = read_post("1001", get)
        self.assertEqual(post.source, "syndication")

        def bad_everywhere(url: str) -> tuple[int, str]:
            if "fxtwitter" in url:
                return (200, _fx_body("1001", created_timestamp=10**20))
            return (200, json.dumps({"favorite_count": 1, "created_at": ["not", "a", "date"]}))

        post, reason = read_post("1001", bad_everywhere)
        self.assertIsNone(post)
        self.assertIn("fxtwitter", reason)


class ReaderGapTests(unittest.TestCase):
    def test_a_reply_without_an_id_is_not_adopted(self) -> None:
        # review 3 item 8
        no_id_fx = json.dumps({"tweet": {"text": "hello", "author": {"screen_name": "ada"}, "likes": 5, "created_timestamp": 1796454720}})
        no_id_syn = json.dumps({"favorite_count": 6, "created_at": "2026-12-05T04:32:32.000Z", "text": "hello", "user": {"screen_name": "ada"}})

        def get(url: str) -> tuple[int, str]:
            return (200, no_id_fx) if "fxtwitter" in url else (200, _syn_body("1001"))

        post, _ = read_post("1001", get)
        self.assertEqual(post.source, "syndication")

        post, reason = read_post("1001", lambda url: (200, no_id_fx if "fxtwitter" in url else no_id_syn))
        self.assertIsNone(post)
        self.assertIn("no post id", reason)

    def test_an_http_client_error_fails_only_that_reader(self) -> None:
        # review 3 item 9: IncompleteRead, RemoteDisconnected and BadStatusLine are HTTPException
        for error in (http.client.IncompleteRead(b"par"), http.client.RemoteDisconnected("closed"), http.client.BadStatusLine("x")):
            with self.subTest(error=type(error).__name__):

                def get(url: str) -> tuple[int, str]:
                    if "fxtwitter" in url:
                        raise error
                    return 200, _syn_body("1001")

                post, _ = read_post("1001", get)
                self.assertEqual(post.source, "syndication")

        def always(url: str) -> tuple[int, str]:
            raise http.client.IncompleteRead(b"")

        post, reason = read_post("1001", always)
        self.assertIsNone(post)
        self.assertIn("fxtwitter", reason)
        self.assertIn("syndication", reason)
