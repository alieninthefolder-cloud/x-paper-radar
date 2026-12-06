import io
import json
import os
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from x_paper_radar.check_cmd import (
    claim_quote_pairs,
    draft_claims_sha256,
    format_semantic_table,
    normalize_semantic,
    run_check,
    semantic_refused,
)
from x_paper_radar.cli import main
from x_paper_radar.grok_cli import DENY_RULES, build_grok_command
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.prompts import JSON_ONLY_LINE, check_prompt
from x_paper_radar.verify_cmd import run_verify

from tests.support import RootCase

_FAST_MODEL = "grok-4.7-build-fast"


def _draft() -> dict:
    return {
        "tldr": "요약",
        "question": "질문",
        "method": "방법",
        "results": [{"claim": "유용하다", "quote": "Widgets are useful.", "section": "1"}],
        "limitations": [{"text": "범위가 좁다", "quote": "We train a model.", "section": "2"}],
        "post_check": {
            "post_claim": "We solved agents.",
            "verdict": "overstated",
            "explanation": "그 문장은 없습니다.",
            "quote": "Widgets are useful.",
            "section": "1",
        },
    }


def _paper() -> dict:
    return {
        "id": "2401.00001",
        "title": "Widget Models",
        "authors": ["Ada Lovelace"],
        "date": "2024-01-15",
        "url": "https://arxiv.org/abs/2401.00001",
        "fulltext_available": True,
        "sections": [
            {"number": "1", "heading": "Introduction", "text": "Widgets are useful."},
            {"number": "2", "heading": "Method", "text": "We train a model."},
        ],
    }


class CheckTests(RootCase):
    def setUp(self) -> None:
        super().setUp()
        self._model = os.environ.get("RADAR_CHECK_MODEL")
        os.environ.pop("RADAR_CHECK_MODEL", None)
        self.addCleanup(self._restore_model)

    def _restore_model(self) -> None:
        if self._model is None:
            os.environ.pop("RADAR_CHECK_MODEL", None)
        else:
            os.environ["RADAR_CHECK_MODEL"] = self._model

    def test_pairs_skip_a_post_with_no_claim(self) -> None:
        draft = _draft()
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = ""
        pairs = claim_quote_pairs(draft)
        self.assertEqual(
            [(pair["kind"], bool(pair.get("skip"))) for pair in pairs],
            [("result", False), ("limitation", False), ("post_check", True)],
        )
        prompt = check_prompt(pairs)
        self.assertIn("TASK: check", prompt)
        self.assertIn(JSON_ONLY_LINE, prompt)
        self.assertIn("authors stating a limitation", prompt)
        self.assertIn("Widgets are useful.", prompt)
        self.assertNotIn("We solved agents.", prompt)
        self.assertNotIn("<verdict>", prompt)
        skipped = normalize_semantic(pairs, {"items": []})
        self.assertEqual(skipped[2]["support"], "n/a")
        self.assertEqual(skipped[2]["reason"], "no_claim")
        self.assertFalse(semantic_refused({"semantic": [skipped[2]]}))
        draft["post_check"]["quote"] = "Widgets are useful."
        sent = claim_quote_pairs(draft)[-1]
        self.assertFalse(sent["skip"])
        self.assertEqual(sent["verdict"], "no_claim")

    def test_missing_or_invalid_judgment_fails_closed(self) -> None:
        pairs = [
            {"kind": "result", "index": 0},
            {"kind": "limitation", "index": 0},
        ]
        semantic = normalize_semantic(pairs, {"items": []})
        self.assertEqual(semantic[0]["support"], "does_not_support")
        self.assertIsNone(semantic[0]["is_author_limitation"])
        self.assertFalse(semantic[1]["is_author_limitation"])
        self.assertTrue(semantic_refused({"semantic": semantic}))
        unknown = normalize_semantic(
            [{"kind": "result", "index": 0}],
            {
                "items": [
                    {
                        "kind": "result",
                        "index": 0,
                        "support": "yes",
                        "is_author_limitation": True,
                        "reason": "kept",
                    }
                ]
            },
        )
        self.assertEqual(unknown[0]["support"], "does_not_support")
        self.assertIsNone(unknown[0]["is_author_limitation"])
        self.assertEqual(unknown[0]["reason"], "kept")
        partial = [
            {
                "kind": "result",
                "index": 0,
                "support": "partial",
                "is_author_limitation": None,
                "reason": "",
            },
            {
                "kind": "limitation",
                "index": 0,
                "support": "supports",
                "is_author_limitation": True,
                "reason": "",
            },
        ]
        self.assertFalse(semantic_refused({"semantic": partial}))
        self.assertFalse(semantic_refused({}))

    def test_post_check_quote_is_judged_against_the_verdict(self) -> None:
        post = claim_quote_pairs(_draft())[-1]
        self.assertEqual(post["verdict"], "overstated")
        self.assertFalse(post["skip"])
        prompt = check_prompt([post])
        self.assertIn("<verdict>", prompt)
        self.assertIn("overstated", prompt)
        self.assertIn("says less than the post", prompt)
        self.assertIn("We solved agents.", prompt)
        self.assertIn("그 문장은 없습니다.", prompt)
        self.assertNotIn("<claim>", prompt)

    def test_reason_column_is_truncated(self) -> None:
        table = format_semantic_table(
            [
                {
                    "kind": "result",
                    "index": 0,
                    "support": "partial",
                    "is_author_limitation": None,
                    "reason": "r" * 90,
                }
            ]
        )
        self.assertIn("kind", table)
        self.assertIn("author_limitation", table)
        self.assertIn("r" * 77 + "...", table)
        self.assertNotIn("r" * 78, table)

    def test_fake_check_writes_semantic_and_keeps_quote_checks(self) -> None:
        folder = paper_dir("2401.00001")
        write_json(folder / "paper.json", _paper())
        write_json(folder / "draft.json", _draft())
        self.assertEqual(run_verify("2401.00001"), 0)
        before = read_json(folder / "verify.json")
        os.environ["RADAR_FAKE_GROK"] = "1"
        captured = io.StringIO()
        with redirect_stdout(captured):
            code = run_check("2401.00001")
        self.assertEqual(code, 0)
        stored = read_json(folder / "verify.json")
        self.assertEqual(stored["checks"], before["checks"])
        self.assertTrue(stored["passed"])
        items = stored["semantic"]["items"]
        self.assertEqual(stored["semantic"]["draft_sha256"], draft_claims_sha256(_draft()))
        self.assertEqual(items[1]["is_author_limitation"], True)
        self.assertEqual(items[2]["support"], "supports")
        self.assertIn("says less than the post", items[2]["reason"])
        text = captured.getvalue()
        self.assertIn("author_limitation", text)
        self.assertIn("supports", text)
        self.assertIn("true", text)
        self.assertIn(str(folder / "verify.json"), text)

    def test_does_not_support_exits_1(self) -> None:
        folder = paper_dir("2401.00001")
        write_json(folder / "paper.json", _paper())
        write_json(folder / "draft.json", _draft())
        run_verify("2401.00001")
        script = self.root / "check.json"
        script.write_text(
            json.dumps(
                {
                    "responses": [
                        {
                            "result": json.dumps(
                                {
                                    "items": [
                                        {
                                            "kind": "result",
                                            "index": 0,
                                            "support": "does_not_support",
                                            "is_author_limitation": None,
                                            "reason": "caption",
                                        },
                                        {
                                            "kind": "limitation",
                                            "index": 0,
                                            "support": "supports",
                                            "is_author_limitation": False,
                                            "reason": "not a caveat",
                                        },
                                        {
                                            "kind": "post_check",
                                            "index": 0,
                                            "support": "supports",
                                            "is_author_limitation": None,
                                            "reason": "ok",
                                        },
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
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        self.assertEqual(run_check("2401.00001"), 1)
        stored = read_json(folder / "verify.json")
        self.assertEqual(stored["semantic"]["items"][0]["support"], "does_not_support")
        self.assertIs(stored["semantic"]["items"][1]["is_author_limitation"], False)

    def test_empty_pairs_do_not_call_grok(self) -> None:
        folder = paper_dir("2401.00001")
        draft = _draft()
        draft["results"] = []
        draft["limitations"] = []
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = ""
        write_json(folder / "paper.json", _paper())
        write_json(folder / "draft.json", draft)
        self.assertEqual(run_verify("2401.00001"), 0)
        with patch("x_paper_radar.grok_cli.subprocess.run") as run:
            code = run_check("2401.00001")
        run.assert_not_called()
        self.assertEqual(code, 0)
        stored = read_json(folder / "verify.json")
        self.assertEqual(stored["semantic"]["draft_sha256"], draft_claims_sha256(draft))
        self.assertEqual(
            stored["semantic"]["items"],
            [
                {
                    "kind": "post_check",
                    "index": 0,
                    "support": "n/a",
                    "is_author_limitation": None,
                    "reason": "no_claim",
                }
            ],
        )

    def test_missing_verify_does_not_call_grok(self) -> None:
        write_json(paper_dir("2401.00001") / "draft.json", _draft())
        with patch("x_paper_radar.grok_cli.subprocess.run") as run:
            self.assertEqual(run_check("2401.00001"), 1)
        run.assert_not_called()
        self.assertEqual(main(["check", "not-an-id"]), 1)

    def test_model_flag_comes_only_from_the_environment(self) -> None:
        self._write_one_pair()
        bare = self._run_check_command(None)
        self.assertNotIn("-m", bare)
        self.assertNotIn(_FAST_MODEL, bare)
        denies = [bare[index + 1] for index, part in enumerate(bare) if part == "--deny"]
        self.assertEqual(denies, list(DENY_RULES))
        self.assertIn(JSON_ONLY_LINE, bare[2])
        chosen = self._run_check_command("grok-test")
        self.assertEqual(chosen[chosen.index("-m") + 1], "grok-test")
        self.assertNotIn(_FAST_MODEL, chosen)
        blank = self._run_check_command("   ")
        self.assertNotIn("-m", blank)
        direct = build_grok_command("grok", "hello", None, ())
        self.assertNotIn("-m", direct)
        with_model = build_grok_command("grok", "hello", None, (), "grok-test")
        self.assertEqual(with_model[with_model.index("-m") + 1], "grok-test")

    def test_source_does_not_name_a_check_model(self) -> None:
        root = Path(__file__).resolve().parents[1] / "src"
        for path in root.rglob("*.py"):
            self.assertNotIn(_FAST_MODEL, path.read_text(encoding="utf-8"), path.name)

    def _write_one_pair(self) -> None:
        folder = paper_dir("2401.00001")
        draft = _draft()
        draft["limitations"] = []
        draft["post_check"]["verdict"] = "no_claim"
        draft["post_check"]["quote"] = ""
        write_json(folder / "paper.json", _paper())
        write_json(folder / "draft.json", draft)
        self.assertEqual(run_verify("2401.00001"), 0)

    def _run_check_command(self, model: str | None) -> list[str]:
        if model is None:
            os.environ.pop("RADAR_CHECK_MODEL", None)
        else:
            os.environ["RADAR_CHECK_MODEL"] = model
        calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            del kwargs
            calls.append(list(command))
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = "grok 1.0.104\n"
                completed.stderr = ""
            else:
                body = {
                    "items": [
                        {
                            "kind": "result",
                            "index": 0,
                            "support": "supports",
                            "is_author_limitation": None,
                            "reason": "ok",
                        }
                    ]
                }
                completed.stdout = json.dumps(
                    {"result": json.dumps(body), "total_cost_usd": 0}
                )
                completed.stderr = ""
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            code = run_check("2401.00001")
        self.assertEqual(code, 0)
        return next(command for command in calls if "--version" not in command)
