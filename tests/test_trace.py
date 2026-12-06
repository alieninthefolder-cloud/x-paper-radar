import json
import os
from unittest.mock import patch

from x_paper_radar.cli import main
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.prompts import trace_define_prompt, trace_spread_prompt
from x_paper_radar.render_cmd import run_render
from x_paper_radar.trace_cmd import (
    normalize_spread,
    normalize_trace,
    run_trace,
    sentences_with_term,
    spread_url,
    trace_document,
)
from x_paper_radar.verify_cmd import run_verify

from tests.support import RootCase

STATUS_URL = "https://x.com/ada/status/99?s=20"


def _paper(sections: list[dict] | None = None) -> dict:
    return {
        "id": "2401.00001",
        "title": "Pain Models",
        "authors": ["Ada Lovelace"],
        "date": "2024-01-15",
        "url": "https://arxiv.org/abs/2401.00001",
        "fulltext_available": True,
        "sections": sections
        if sections is not None
        else [
            {
                "number": "1",
                "heading": "Introduction",
                "text": "Pain means a measured signal. A painless method is separate. Spain is a place.",
            }
        ],
    }


def _write_paper(sections: list[dict] | None = None) -> None:
    write_json(paper_dir("2401.00001") / "paper.json", _paper(sections))


def _script(responses: list[dict]) -> str:
    path = paper_dir("2401.00001").parent / "script.json"
    path.write_text(json.dumps({"responses": responses}), encoding="utf-8")
    return str(path)


def _envelope(payload: dict) -> dict:
    return {"type": "result", "result": json.dumps(payload), "total_cost_usd": 0.01}


def _define_item(quote: str, section: str = "1", role: str = "define") -> dict:
    return {"quote": quote, "section": section, "role": role}


def _spread_item(url: str = STATUS_URL, **overrides) -> dict:
    item = {
        "stage": "viral_post",
        "source": "Ada",
        "date": "2026-02-01",
        "url": url,
        "phrase": '"pain" is solved',
        "quotes_around_term": True,
        "shift": "The post treats the term as a solved problem.",
        "verified": True,
    }
    item.update(overrides)
    return item


class TraceTests(RootCase):
    def test_word_match_skips_words_that_only_contain_the_term(self) -> None:
        sections = _paper()["sections"]
        quotes = [item["quote"] for item in sentences_with_term(sections, "pain")]
        self.assertEqual(quotes, ["Pain means a measured signal."])
        self.assertEqual(sentences_with_term(sections, "  "), [])

    def test_candidate_list_stops_at_forty_sentences(self) -> None:
        sections = [
            {"number": str(index), "heading": "S", "text": f"Pain is item {index}."}
            for index in range(41)
        ]
        found = sentences_with_term(sections, "pain")
        self.assertEqual(len(found), 40)
        self.assertNotIn("Pain is item 40.", [item["quote"] for item in found])

    def test_spread_url_keeps_an_x_status_query(self) -> None:
        self.assertEqual(spread_url(f"  {STATUS_URL}  "), STATUS_URL)
        items = normalize_spread([_spread_item(), {"phrase": "", "url": STATUS_URL}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], STATUS_URL)
        self.assertIs(items[0]["verified"], False)
        self.assertIs(items[0]["quotes_around_term"], True)

    def test_spread_keeps_eight_items(self) -> None:
        raw = [_spread_item(phrase=f"phrase {index}") for index in range(9)]
        self.assertEqual(len(normalize_spread(raw)), 8)

    def test_spread_prompt_asks_for_verbatim_phrases_and_urls(self) -> None:
        prompt = trace_spread_prompt(
            term="pain",
            title="Pain Models",
            arxiv_id="2401.00001",
            lang="ko",
            definitions=[],
        )
        self.assertIn("TASK: trace_spread", prompt)
        self.assertIn("verbatim", prompt)
        self.assertIn("x.com", prompt)
        self.assertIn("query", prompt)
        self.assertIn("X search", prompt)
        self.assertIn("web search", prompt)
        self.assertIn("Write shift in Korean.", prompt)
        define = trace_define_prompt(term="pain", title="Pain Models", candidates=[])
        self.assertIn("TASK: trace_define", define)
        self.assertIn("verbatim", define)

    def test_trace_verifies_the_definition_and_keeps_the_status_url(self) -> None:
        _write_paper()
        os.environ["RADAR_FAKE_GROK"] = "1"
        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=AssertionError("real grok")):
            code = run_trace("2401.00001", "pain", "ko")
        self.assertEqual(code, 0)
        folder = paper_dir("2401.00001")
        stored = read_json(folder / "trace.json")
        self.assertEqual(stored["term"], "pain")
        self.assertEqual(len(stored["definitions"]), 1)
        definition = stored["definitions"][0]
        self.assertIs(definition["verified"], True)
        self.assertEqual(definition["status"], "PASS")
        self.assertEqual(definition["section"], "1 Introduction")
        self.assertEqual(definition["reason"], "exact")
        self.assertEqual(stored["spread"][0]["url"], STATUS_URL)
        self.assertIs(stored["spread"][0]["verified"], False)
        page = (folder / "trace.md").read_text(encoding="utf-8")
        self.assertIn("# How the word travelled", page)
        self.assertIn("Pain means a measured signal.", page)
        self.assertIn('"pain" is solved', page)
        self.assertLess(page.index("Pain means a measured signal."), page.index('"pain" is solved'))

    def test_ambiguous_section_label_still_passes(self) -> None:
        _write_paper(
            [
                {"number": "5.2", "heading": "Results", "text": "The score is high."},
                {"number": "", "heading": "Results", "text": "Pain means a measured signal."},
            ]
        )
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = _script(
            [
                _envelope(
                    {
                        "items": [
                            _define_item("Pain means a measured signal.", "Results"),
                        ]
                    }
                ),
                _envelope({"items": [_spread_item()]}),
            ]
        )
        self.assertEqual(run_trace("2401.00001", "pain"), 0)
        definition = read_json(paper_dir("2401.00001") / "trace.json")["definitions"][0]
        self.assertIs(definition["verified"], True)
        self.assertEqual(definition["section"], "Results")
        self.assertIn("ambiguous_label", definition["reason"])

    def test_a_definition_quote_that_is_not_in_the_paper_fails(self) -> None:
        _write_paper()
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = _script(
            [
                _envelope({"items": [_define_item("Pain is solved.")]}),
                _envelope({"items": [_spread_item()]}),
            ]
        )
        self.assertEqual(run_trace("2401.00001", "pain"), 1)
        stored = read_json(paper_dir("2401.00001") / "trace.json")
        self.assertIs(stored["definitions"][0]["verified"], False)
        self.assertEqual(stored["definitions"][0]["status"], "FAIL")
        self.assertEqual(stored["spread"][0]["url"], STATUS_URL)
        page = (paper_dir("2401.00001") / "trace.md").read_text(encoding="utf-8")
        self.assertIn("FAIL:", page)

    def test_only_three_definitions_are_kept(self) -> None:
        text = " ".join(f"Pain means case {index}." for index in range(4))
        _write_paper([{"number": "1", "heading": "Introduction", "text": text}])
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = _script(
            [
                _envelope(
                    {
                        "items": [
                            _define_item(f"Pain means case {index}.") for index in range(4)
                        ]
                    }
                ),
                _envelope({"items": []}),
            ]
        )
        self.assertEqual(run_trace("2401.00001", "pain"), 0)
        stored = read_json(paper_dir("2401.00001") / "trace.json")
        self.assertEqual(len(stored["definitions"]), 3)
        self.assertTrue(all(item["verified"] for item in stored["definitions"]))

    def test_no_matching_sentence_skips_the_define_call(self) -> None:
        _write_paper([{"number": "1", "heading": "Introduction", "text": "Widgets are useful."}])
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = _script([_envelope({"items": [_spread_item()]})])
        self.assertEqual(run_trace("2401.00001", "pain"), 0)
        stored = read_json(paper_dir("2401.00001") / "trace.json")
        self.assertEqual(stored["definitions"], [])
        self.assertEqual(stored["spread"][0]["url"], STATUS_URL)

    def test_render_adds_the_trace_section_and_a_trace_only_page(self) -> None:
        folder = paper_dir("2401.00001")
        _write_paper([{"number": "1", "heading": "Introduction", "text": "Widgets are useful."}])
        write_json(
            folder / "draft.json",
            {
                "arxiv_id": "2401.00001",
                "lang": "ko",
                "post_url": "https://x.com/ada/status/1",
                "truncation_notes": [],
                "tldr": "위젯을 다룹니다.",
                "question": "위젯은 유용한가?",
                "method": "모델을 학습합니다.",
                "results": [{"claim": "유용합니다.", "quote": "Widgets are useful.", "section": "1"}],
                "limitations": [],
                "post_check": {
                    "post_claim": "title",
                    "verdict": "no_claim",
                    "explanation": "",
                    "quote": "",
                    "section": "",
                },
            },
        )
        self.assertEqual(run_verify("2401.00001"), 0)
        write_json(
            folder / "trace.json",
            {
                "arxiv_id": "2401.00001",
                "term": "pain",
                "lang": "ko",
                "definitions": [
                    {
                        "quote": "Pain means a measured signal.",
                        "section": "1 Introduction",
                        "role": "define",
                        "verified": True,
                        "status": "PASS",
                        "reason": "exact",
                        "ratio": 1.0,
                    }
                ],
                "spread": [_spread_item()],
            },
        )
        out = self.root / "site"
        self.assertEqual(run_render("2401.00001", str(out)), 0)
        text = (out / "pain-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("## How the word travelled", text)
        self.assertIn("한 줄 요약", text)
        self.assertIn("| paper | 1 Introduction | Pain means a measured signal. | - | defines the term |", text)
        self.assertIn("| viral_post | Ada · 2026-02-01 |", text)
        self.assertIn('"pain" is solved', text)
        self.assertLess(text.index("defines the term"), text.index('"pain" is solved'))
        (folder / "draft.json").unlink()
        (folder / "verify.json").unlink()
        trace_out = self.root / "trace-site"
        self.assertEqual(main(["render", "2401.00001", "--out", str(trace_out)]), 0)
        page = (trace_out / "pain-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("draft: false", page)
        self.assertIn("## How the word travelled", page)
        self.assertIn('"pain" is solved', page)
        self.assertNotIn("한 줄 요약", page)
        self.assertNotIn("Semantic check not run", page)

    def test_cli_trace_uses_the_fake_fixtures(self) -> None:
        _write_paper()
        os.environ["RADAR_FAKE_GROK"] = "1"
        self.assertEqual(main(["trace", "2401.00001", "--term", "pain", "--lang", "en"]), 0)
        stored = read_json(paper_dir("2401.00001") / "trace.json")
        self.assertEqual(stored["lang"], "en")
        self.assertIs(stored["spread"][0]["verified"], False)

    def test_normalize_trace_rebuilds_the_abstract_and_confirms_only_a_status_url(self) -> None:
        paper = _paper(
            [
                {
                    "number": "",
                    "heading": "Abstract",
                    "text": "Other work is unrelated. Pain means a measured signal.",
                }
            ]
        )
        paper["date"] = "2026-09-14"
        paper["url"] = "https://arxiv.org/abs/2609.16247"
        trace = {
            "arxiv_id": "2609.16247",
            "term": "pain",
            "lang": "en",
            "definitions": [],
            "spread": [
                {
                    "stage": "paper_abstract",
                    "source": "model",
                    "date": "2026-11-03",
                    "url": "https://example.com/wrong",
                    "phrase": "The model invented a date.",
                    "quotes_around_term": False,
                    "shift": "wrong",
                    "verified": False,
                },
                {
                    "stage": "author",
                    "source": "Valen Tagliabue",
                    "date": "2026-10-01",
                    "url": "https://blog.example/pain",
                    "phrase": "pain is everywhere",
                    "quotes_around_term": False,
                    "shift": "A blog widened it.",
                    "verified": True,
                },
                _spread_item(stage="author", source="Ada", phrase="pain on x"),
            ],
        }
        normalized = normalize_trace(trace, paper)
        self.assertEqual(normalize_trace(normalized, paper), normalized)
        abstract = normalized["spread"][0]
        self.assertEqual(abstract["date"], "2026-09-14")
        self.assertEqual(abstract["url"], "https://arxiv.org/abs/2609.16247")
        self.assertEqual(abstract["phrase"], "Pain means a measured signal.")
        self.assertIs(abstract["verified"], True)
        self.assertEqual(abstract["status"], "PASS")
        self.assertEqual(abstract["reason"], "exact")
        stored = json.dumps(normalized)
        self.assertNotIn("2026-11-03", stored)
        self.assertNotIn("The model invented a date.", stored)
        self.assertEqual(normalized["spread"][1]["source"], "Valen Tagliabue")
        self.assertIs(normalized["spread"][1]["author_confirmed"], False)
        self.assertIs(normalized["spread"][1]["verified"], False)
        self.assertIs(normalized["spread"][2]["author_confirmed"], True)
        self.assertEqual(normalized["spread"][2]["url"], STATUS_URL)
        self.assertEqual(
            [item.get("stage") for item in normalized["spread"]],
            ["paper_abstract", "author", "author"],
        )
        page = trace_document(normalized)
        self.assertIn("| author (unconfirmed) | Valen Tagliabue · 2026-10-01 |", page)
        self.assertIn("| author | Ada · 2026-02-01 |", page)

    def test_normalize_trace_drops_a_model_abstract_when_the_term_is_absent(self) -> None:
        paper = _paper(
            [{"number": "", "heading": "Abstract", "text": "No matching word here."}]
        )
        trace = {
            "term": "pain",
            "spread": [
                {
                    "stage": "paper_abstract",
                    "date": "2026-11-03",
                    "url": "https://example.com/wrong",
                    "phrase": "pain",
                    "source": "model",
                    "verified": False,
                },
                _spread_item(),
            ],
        }
        normalized = normalize_trace(trace, paper)
        self.assertEqual(len(normalized["spread"]), 1)
        self.assertEqual(normalized["spread"][0]["stage"], "viral_post")
        self.assertNotIn("author_confirmed", normalized["spread"][0])

    def test_reprocess_normalizes_without_calling_grok(self) -> None:
        paper = _paper(
            [
                {
                    "number": "",
                    "heading": "Abstract",
                    "text": "Pain means a measured signal.",
                }
            ]
        )
        paper["date"] = "2026-09-14"
        paper["url"] = "https://arxiv.org/abs/2609.16247"
        folder = paper_dir("2401.00001")
        write_json(folder / "paper.json", paper)
        write_json(
            folder / "trace.json",
            {
                "arxiv_id": "2401.00001",
                "term": "pain",
                "lang": "en",
                "definitions": [
                    {
                        "quote": "Pain means a measured signal.",
                        "section": "Abstract",
                        "role": "define",
                        "verified": True,
                    }
                ],
                "spread": [
                    {
                        "stage": "paper_abstract",
                        "source": "model",
                        "date": "2026-11-03",
                        "url": "https://example.com/wrong",
                        "phrase": "The model invented a date.",
                        "quotes_around_term": False,
                        "shift": "wrong",
                        "verified": False,
                    },
                    {
                        "stage": "author",
                        "source": "Valen Tagliabue",
                        "date": "2026-10-01",
                        "url": "https://blog.example/pain",
                        "phrase": "pain is everywhere",
                        "quotes_around_term": False,
                        "shift": "A blog widened it.",
                        "verified": True,
                    },
                ],
            },
        )
        with patch(
            "x_paper_radar.trace_cmd.complete",
            side_effect=AssertionError("grok"),
        ):
            code = main(["trace", "2401.00001", "--term", "pain", "--reprocess"])
        self.assertEqual(code, 0)
        stored = read_json(folder / "trace.json")
        self.assertEqual(stored["lang"], "en")
        self.assertEqual(stored["spread"][0]["date"], "2026-09-14")
        self.assertEqual(stored["spread"][0]["phrase"], "Pain means a measured signal.")
        self.assertIs(stored["spread"][0]["verified"], True)
        self.assertIs(stored["spread"][1]["author_confirmed"], False)
        page = (folder / "trace.md").read_text(encoding="utf-8")
        self.assertIn("author (unconfirmed)", page)
        self.assertIn("2026-09-14", page)
        self.assertNotIn("2026-11-03", page)
        out = self.root / "site"
        self.assertEqual(run_render("2401.00001", str(out)), 0)
        rendered = (out / "pain-models" / "index.md").read_text(encoding="utf-8")
        self.assertIn("| author (unconfirmed) |", rendered)
        self.assertIn("| paper_abstract | arXiv · 2026-09-14 |", rendered)

    def test_trace_replaces_the_model_abstract_after_the_spread_call(self) -> None:
        paper = _paper(
            [
                {
                    "number": "",
                    "heading": "Abstract",
                    "text": "Pain means a measured signal.",
                }
            ]
        )
        paper["date"] = "2026-09-14"
        paper["url"] = "https://arxiv.org/abs/2609.16247"
        write_json(paper_dir("2401.00001") / "paper.json", paper)
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = _script(
            [
                _envelope(
                    {"items": [_define_item("Pain means a measured signal.", "Abstract")]}
                ),
                _envelope(
                    {
                        "items": [
                            {
                                "stage": "paper_abstract",
                                "source": "model",
                                "date": "2026-11-03",
                                "url": "https://example.com/wrong",
                                "phrase": "The model invented a date.",
                                "quotes_around_term": False,
                                "shift": "wrong",
                            },
                            {
                                "stage": "author",
                                "source": "Valen Tagliabue",
                                "date": "2026-10-01",
                                "url": "https://blog.example/pain",
                                "phrase": "pain is everywhere",
                                "quotes_around_term": False,
                                "shift": "A blog widened it.",
                            },
                        ]
                    }
                ),
            ]
        )
        self.assertEqual(run_trace("2401.00001", "pain"), 0)
        stored = read_json(paper_dir("2401.00001") / "trace.json")
        self.assertEqual(stored["spread"][0]["date"], "2026-09-14")
        self.assertEqual(stored["spread"][0]["url"], "https://arxiv.org/abs/2609.16247")
        self.assertEqual(stored["spread"][0]["phrase"], "Pain means a measured signal.")
        self.assertIs(stored["spread"][0]["verified"], True)
        self.assertIs(stored["spread"][1]["author_confirmed"], False)
        self.assertNotIn("The model invented a date.", json.dumps(stored))
