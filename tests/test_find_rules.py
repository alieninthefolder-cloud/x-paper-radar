import json
import os
import unittest

from x_paper_radar.config import load_config
from x_paper_radar.find_cmd import (
    compute_score,
    extract_arxiv_id,
    format_candidate_table,
    normalize_paper_url,
    partition_candidates,
    resolved_arxiv_id,
    run_find,
)
from x_paper_radar.grok_cli import reset_fake_state
from x_paper_radar.prompts import FIND_SCHEMA, chunk_handles, find_prompt

from tests.support import RootCase

ALLOWLIST = [
    "dair_ai",
    "omarsar0",
    "rohanpaul_ai",
    "_akhaliq",
    "iScienceLuvr",
    "emollick",
    "TheTuringPost",
    "AnthropicAI",
    "OpenAI",
    "GoogleDeepMind",
    "AIatMeta",
    "DrJimFan",
    "askalphaxiv",
    "simonw",
    "HuggingPapers",
    "jiqizhixin",
]
DENYLIST = [
    "arnaudmercier",
    "Memoirs",
    "SciFi",
    "QuantumPapers",
    "HEPPhenoPapers",
    "TheoryPapers",
    "OWW",
    "HEI",
    "MCombinatorics",
    "FSFG",
    "bigdata",
]


def _radar(general: int = 300, allow: int = 100):
    from x_paper_radar.config import RadarConfig

    return RadarConfig(
        allowlist=tuple(ALLOWLIST),
        denylist=tuple(DENYLIST),
        min_likes_general=general,
        min_likes_allowlist=allow,
    )


def _post(
    handle: str,
    paper_url: str,
    *,
    likes: int = 400,
    reposts: int = 0,
    arxiv_id: str = "",
    claim: str = "claim",
    author: bool = False,
    has_claim: bool = True,
    link_location: str = "post",
    source: str = "tool",
) -> dict:
    return {
        "post_url": f"https://x.com/{handle}/status/1",
        "author_handle": handle,
        "posted_at": "2026-12-05T00:00:00Z",
        "arxiv_id": arxiv_id,
        "paper_url": paper_url,
        "post_claim": claim,
        "likes": likes,
        "reposts": reposts,
        "link_location": link_location,
        "is_author_post": author,
        "has_claim": has_claim,
        "engagement_source": source,
    }


class ConfigTests(unittest.TestCase):
    def test_committed_config_matches_the_spec(self) -> None:
        config = load_config()
        self.assertEqual(list(config.allowlist), ALLOWLIST)
        self.assertEqual(list(config.denylist), DENYLIST)
        self.assertEqual(config.min_likes_general, 300)
        self.assertEqual(config.min_likes_allowlist, 100)


class LinkTests(unittest.TestCase):
    def test_extracts_arxiv_ids_from_the_accepted_hosts(self) -> None:
        cases = {
            "https://arxiv.org/abs/2401.12345": "2401.12345",
            "https://arxiv.org/pdf/2401.12345.pdf": "2401.12345",
            "https://arxiv.org/html/2401.00002v3": "2401.00002v3",
            "https://arxiv.org/pdf/2401.12345v2.pdf": "2401.12345v2",
            "http://www.arxiv.org/abs/2401.12345v2?utm_source=x#sec": "2401.12345v2",
            "https://export.arxiv.org/abs/2401.12345": "2401.12345",
            "https://arxiv.org:443/abs/2401.12345": "2401.12345",
            "https://alphaxiv.org/abs/2401.12345/": "2401.12345",
            "https://www.alphaxiv.org/overview/2401.12345": "2401.12345",
            "https://www.huggingface.co/papers/2401.12345": "2401.12345",
            "https://doi.org/10.1145/1234": "",
            "https://dx.doi.org/10.1145/1234": "",
            "https://lab.example.edu/papers/widget": "",
            "https://ar5iv.labs.arxiv.org/html/2401.12345": "",
            "not a url": "",
            "mailto:reader@example.com": "",
        }
        for url, expected in cases.items():
            self.assertEqual(extract_arxiv_id(url), expected, url)

    def test_normalizes_host_scheme_slash_and_fragment(self) -> None:
        self.assertEqual(
            normalize_paper_url("http://www.Lab.example.edu/post/#intro"),
            "https://lab.example.edu/post",
        )
        self.assertEqual(normalize_paper_url("   "), "")

    def test_url_id_wins_and_a_blog_keeps_a_valid_model_id(self) -> None:
        self.assertEqual(
            resolved_arxiv_id("2401.99999", "https://arxiv.org/abs/2401.00001"),
            "2401.00001",
        )
        self.assertEqual(
            resolved_arxiv_id("2401.00001", "https://lab.example.edu/post"),
            "2401.00001",
        )
        self.assertEqual(
            resolved_arxiv_id("not-an-id", "https://lab.example.edu/post"),
            "",
        )


class ScoreTests(unittest.TestCase):
    def test_score_is_likes_plus_twice_reposts_with_the_two_bonuses(self) -> None:
        self.assertEqual(compute_score(10, 3, False, False), 16)
        self.assertEqual(compute_score(100, 0, True, False), 150)
        self.assertEqual(compute_score(100, 0, False, True), 130)
        self.assertEqual(compute_score(100, 0, True, True), 195)
        self.assertEqual(compute_score(400, 1, False, True), round(402 * 1.3, 4))


class PartitionTests(unittest.TestCase):
    def test_drops_denylist_and_missing_urls(self) -> None:
        config = _radar()
        chosen, rejected = partition_candidates(
            [
                _post("BigData", "https://arxiv.org/abs/2401.00001", likes=99999),
                _post("@arnaudmercier", "https://arxiv.org/abs/2401.00002", likes=99999),
                _post("ada", "", likes=99999),
                _post("ada", "not a url", likes=99999),
                "nope",
                None,
            ],
            config,
            limit=10,
        )
        self.assertEqual(chosen, [])
        self.assertEqual(rejected, [])

    def test_drops_posts_without_an_arxiv_id_as_no_arxiv(self) -> None:
        chosen, rejected = partition_candidates(
            [
                _post("ada", "https://doi.org/10.1000/xyz", likes=99999),
                _post("bob", "https://lab.example.edu/post", likes=99999, arxiv_id="not-an-id"),
                _post("cara", "https://lab.example.edu/post", likes=10),
                _post("dan", "https://lab.example.edu/blog", likes=300, arxiv_id="2401.00005"),
            ],
            _radar(),
            limit=10,
        )
        self.assertEqual([item["author_handle"] for item in chosen], ["dan"])
        self.assertEqual(
            [(item["author_handle"], item["reason"]) for item in rejected],
            [("ada", "no_arxiv"), ("bob", "no_arxiv"), ("cara", "no_arxiv")],
        )
        self.assertEqual(rejected[0]["paper_url"], "https://doi.org/10.1000/xyz")

    def test_display_like_counts_are_read_with_the_shared_parser(self) -> None:
        # item 8: "1.2K" used to become 0 and drop the post as below_threshold
        chosen, rejected = partition_candidates(
            [_post("ada", "https://arxiv.org/abs/2401.00001", likes="1.2K")],
            _radar(),
            limit=10,
        )
        self.assertEqual(rejected, [])
        self.assertEqual(chosen[0]["likes"], 1200)

    def test_old_style_arxiv_ids_are_unsupported_not_missing(self) -> None:
        # item 13: hep-th/9901001 is a real arXiv id the pipeline does not read
        chosen, rejected = partition_candidates(
            [
                _post("ada", "https://arxiv.org/abs/hep-th/9901001", likes=999),
                _post("bob", "https://lab.example.edu/post", likes=999, arxiv_id="math.GT/0309136v2"),
                _post("cara", "https://doi.org/10.1000/xyz", likes=999),
            ],
            _radar(),
            limit=10,
        )
        self.assertEqual(chosen, [])
        self.assertEqual(
            [(item["author_handle"], item["reason"]) for item in rejected],
            [("ada", "unsupported_arxiv_id"), ("bob", "unsupported_arxiv_id"), ("cara", "no_arxiv")],
        )

    def test_a_url_with_an_old_style_id_is_unsupported_even_with_a_new_style_model_id(self) -> None:
        # review 3 item 11: never swap in the model's id for the paper the URL names
        chosen, rejected = partition_candidates(
            [
                _post("ada", "https://arxiv.org/abs/hep-th/9901001", likes=999, arxiv_id="2401.00001"),
                _post("bob", "https://arxiv.org/pdf/math.GT/0309136v2.pdf", likes=999, arxiv_id="2401.00002"),
            ],
            _radar(),
            limit=10,
        )
        self.assertEqual(chosen, [])
        self.assertEqual([item["reason"] for item in rejected], ["unsupported_arxiv_id", "unsupported_arxiv_id"])
        self.assertEqual([item["fetchable"] for item in rejected], [False, False])

    def test_a_url_id_that_differs_from_the_model_id_is_a_conflict(self) -> None:
        chosen, rejected = partition_candidates(
            [
                _post("ada", "https://arxiv.org/abs/2401.00001", likes=999, arxiv_id="2401.00002"),
                _post("bob", "https://arxiv.org/abs/2401.00003v2", likes=999, arxiv_id="2401.00003"),
                _post("cara", "https://arxiv.org/abs/2401.00004", likes=999, arxiv_id="hep-th/9901001"),
                _post("dan", "https://arxiv.org/abs/2401.00005", likes=999, arxiv_id=""),
            ],
            _radar(),
            limit=10,
        )
        self.assertEqual([item["author_handle"] for item in chosen], ["bob", "dan"])
        self.assertEqual([(item["author_handle"], item["reason"]) for item in rejected], [("ada", "arxiv_id_conflict"), ("cara", "arxiv_id_conflict")])
        self.assertEqual(rejected[0]["arxiv_id"], "2401.00001")
        self.assertFalse(rejected[0]["fetchable"])

    def test_threshold_uses_likes_only_and_the_allowlist_floor(self) -> None:
        config = _radar()
        chosen, rejected = partition_candidates(
            [
                _post("@Dair_AI", "https://arxiv.org/abs/2401.00001", likes=100),
                _post("dair_ai", "https://arxiv.org/abs/2401.00002", likes=99),
                _post("ada", "https://arxiv.org/abs/2401.00003", likes=300),
                _post("bob", "https://arxiv.org/abs/2401.00004", likes=299),
                _post("cara", "https://doi.org/10.1000/xyz", likes=10, reposts=10000),
            ],
            config,
            limit=10,
        )
        self.assertEqual([item["author_handle"] for item in chosen], ["ada", "Dair_AI"])
        allowlisted = next(item for item in chosen if item["author_handle"] == "Dair_AI")
        self.assertEqual(allowlisted["score"], 150)
        self.assertTrue(allowlisted["fetchable"])
        self.assertFalse(next(item["fetchable"] for item in rejected if item["author_handle"] == "cara"))
        reasons = {item["author_handle"]: item["reason"] for item in rejected}
        self.assertEqual(reasons["dair_ai"], "below_threshold")
        self.assertEqual(reasons["bob"], "below_threshold")
        self.assertEqual(reasons["cara"], "no_arxiv")

    def test_sorts_by_score_and_dedupes_by_arxiv_id(self) -> None:
        config = _radar()
        chosen, rejected = partition_candidates(
            [
                _post("stranger", "https://arxiv.org/abs/2401.00009", likes=400),
                _post("dair_ai", "https://arxiv.org/abs/2401.00008", likes=300),
                _post("low", "https://arxiv.org/pdf/2401.00001.pdf", likes=300, arxiv_id=""),
                _post(
                    "high",
                    "https://alphaxiv.org/abs/2401.00001",
                    likes=500,
                    arxiv_id="2401.00001v2",
                ),
                _post("first", "https://www.Lab.example.edu/post/", likes=400, claim="first"),
                _post("second", "https://lab.example.edu/post#section", likes=400, claim="second"),
            ],
            config,
            limit=10,
        )
        self.assertEqual(
            [item["author_handle"] for item in chosen],
            ["high", "dair_ai", "stranger"],
        )
        self.assertEqual(chosen[0]["arxiv_id"], "2401.00001")
        self.assertEqual(chosen[0]["score"], 500)
        self.assertEqual(chosen[1]["score"], 450)
        reasons = {item["author_handle"]: item["reason"] for item in rejected}
        self.assertEqual(reasons["low"], "duplicate")
        self.assertEqual(reasons["first"], "no_arxiv")
        self.assertEqual(reasons["second"], "no_arxiv")

    def test_equal_score_keeps_the_first_post(self) -> None:
        chosen, _ = partition_candidates(
            [
                _post("ada", "https://arxiv.org/abs/2401.00001", likes=300, claim="first"),
                _post("bob", "https://arxiv.org/abs/2401.00001", likes=300, claim="second"),
            ],
            _radar(),
            limit=10,
        )
        self.assertEqual(len(chosen), 1)
        self.assertEqual(chosen[0]["post_claim"], "first")

    def test_rejected_order_is_threshold_then_duplicate_then_limit(self) -> None:
        chosen, rejected = partition_candidates(
            [
                _post("low", "https://arxiv.org/abs/2401.00001", likes=10),
                _post("top", "https://arxiv.org/abs/2401.00002", likes=500),
                _post("mid", "https://arxiv.org/abs/2401.00002", likes=400),
                _post("ok", "https://arxiv.org/abs/2401.00003", likes=300),
            ],
            _radar(),
            limit=1,
        )
        self.assertEqual([item["author_handle"] for item in chosen], ["top"])
        self.assertEqual(
            [(item["author_handle"], item["reason"]) for item in rejected],
            [("low", "below_threshold"), ("mid", "duplicate"), ("ok", "over_limit")],
        )

    def test_coerces_flags_and_hides_rejected_rows_from_the_table(self) -> None:
        chosen, rejected = partition_candidates(
            [
                _post(
                    "ada",
                    "https://lab.example.edu/post",
                    likes=300,
                    arxiv_id="2401.00001",
                    has_claim="yes",
                    link_location="REPLY",
                    source="",
                    claim="x" * 81,
                ),
                _post(
                    "bob",
                    "https://lab.example.edu/other",
                    likes=10,
                    claim="HIDDEN_CLAIM",
                    link_location="sideways",
                ),
            ],
            _radar(),
            limit=10,
        )
        self.assertTrue(chosen[0]["has_claim"])
        self.assertEqual(chosen[0]["link_location"], "reply")
        self.assertEqual(chosen[0]["engagement_source"], "tool")
        self.assertTrue(chosen[0]["fetchable"])
        self.assertFalse(rejected[0]["fetchable"])
        self.assertEqual(rejected[0]["link_location"], "post")
        table = format_candidate_table(chosen)
        self.assertIn("score", table)
        self.assertIn("handle", table)
        self.assertIn("fetchable", table)
        self.assertIn("has_claim", table)
        self.assertIn("x" * 77 + "...", table)
        self.assertNotIn("HIDDEN_CLAIM", table)
        self.assertIn("(no candidates)", format_candidate_table([]))


class PromptTests(unittest.TestCase):
    def test_prompt_chunks_allowlist_and_states_both_strategies(self) -> None:
        prompt = find_prompt(48, 10, "LLM agents")
        self.assertIn("x_keyword_search", prompt)
        self.assertIn("x_semantic_search", prompt)
        self.assertIn("x_thread_fetch", prompt)
        self.assertIn("author's own replies", prompt)
        self.assertIn("min_faves:300", prompt)
        self.assertIn("alphaxiv.org/abs/ID", prompt)
        self.assertIn("huggingface.co/papers/ID", prompt)
        self.assertIn("doi.org", prompt)
        self.assertIn("from:dair_ai OR from:omarsar0 OR from:rohanpaul_ai OR from:_akhaliq", prompt)
        self.assertEqual(len(chunk_handles(ALLOWLIST)), 4)
        item = FIND_SCHEMA["properties"]["items"]["items"]
        for field in (
            "paper_url",
            "link_location",
            "is_author_post",
            "has_claim",
            "engagement_source",
        ):
            self.assertIn(field, item["required"])


class FindConfigRunTests(RootCase):
    def setUp(self) -> None:
        super().setUp()
        reset_fake_state()
        self.addCleanup(reset_fake_state)

    def test_missing_config_fails_before_a_model_call(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        code = run_find(48, 10, "", str(self.root / "missing.json"))
        self.assertEqual(code, 1)
        self.assertFalse((self.root / "runs").exists())

    def test_config_path_overrides_the_like_floor(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        config_path = self.root / "low.json"
        config_path.write_text(
            json.dumps(
                {
                    "allowlist": ["dair_ai"],
                    "denylist": ["bigdata"],
                    "min_likes_general": 5,
                    "min_likes_allowlist": 1,
                }
            ),
            encoding="utf-8",
        )
        script = self.root / "script.json"
        script.write_text(
            json.dumps(
                {
                    "responses": [
                        {
                            "result": json.dumps(
                                {
                                    "items": [
                                        _post(
                                            "ada",
                                            "https://arxiv.org/abs/2401.00001",
                                            likes=10,
                                            arxiv_id="2401.00001",
                                            claim="small post",
                                        )
                                    ]
                                }
                            ),
                            "total_cost_usd": 0.01,
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        code = run_find(12, 5, "agents", str(config_path))
        self.assertEqual(code, 0)
        from datetime import date

        document = json.loads(
            (self.root / "runs" / date.today().isoformat() / "candidates.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(document["chosen"][0]["likes"], 10)
        self.assertEqual(document["chosen"][0]["post_claim"], "small post")
        self.assertEqual(document["config"]["min_likes_general"], 5)
        self.assertEqual(document["rejected"], [])

    def test_bad_config_json_is_rejected(self) -> None:
        path = self.root / "bad.json"
        path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_config(path)
