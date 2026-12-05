import json
import subprocess
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from x_paper_radar.grok_cli import (
    GROK_TOOL_ALLOWLIST,
    GrokCLIError,
    complete,
    reset_fake_state,
)

from tests.support import RootCase

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class GrokCliTests(RootCase):
    def setUp(self) -> None:
        super().setUp()
        reset_fake_state()
        self.addCleanup(reset_fake_state)

    def test_fake_mode_parses_result_string_and_cost(self) -> None:
        import os

        os.environ["RADAR_FAKE_GROK"] = "1"
        call = complete("hello", kind="parse")
        self.assertEqual(call.result, "plain text result")
        self.assertEqual(call.total_cost_usd, 0.5)
        self.assertFalse(call.retried)
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        line = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(line["total_cost_usd"], 0.5)
        self.assertFalse(line["retried"])
        self.assertEqual(line["kind"], "parse")

    def test_retries_once_when_output_is_not_json(self) -> None:
        import os

        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = str(FIXTURES / "grok_retry.json")
        call = complete("hello", kind="retry")
        self.assertEqual(call.result, '{"ok": true}')
        self.assertEqual(call.total_cost_usd, 0.25)
        self.assertTrue(call.retried)
        payload = json.loads(call.result)
        self.assertTrue(payload["ok"])

    def test_retries_when_json_has_no_string_result(self) -> None:
        import os

        script = self.root / "script.json"
        script.write_text(
            json.dumps(
                {
                    "responses": [
                        {"type": "result", "total_cost_usd": 1},
                        {"result": "ok", "total_cost_usd": 0.2},
                    ]
                }
            ),
            encoding="utf-8",
        )
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        call = complete("hello", kind="retry")
        self.assertEqual(call.result, "ok")
        self.assertTrue(call.retried)
        self.assertEqual(call.total_cost_usd, 0.2)

    def test_second_non_json_output_raises(self) -> None:
        import os

        script = self.root / "bad.json"
        script.write_text(
            json.dumps({"responses": ["nope", "still nope"]}),
            encoding="utf-8",
        )
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        with self.assertRaises(GrokCLIError):
            complete("hello", kind="retry")
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        self.assertFalse(log_path.exists())

    def test_real_command_shape_does_not_spawn_grok(self) -> None:
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            seen["timeout"] = kwargs.get("timeout")
            completed = subprocess.CompletedProcess(command, 0)
            completed.stdout = json.dumps({"result": "ok", "total_cost_usd": 0})
            completed.stderr = ""
            return completed

        schema = {"type": "object"}
        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            call = complete("hello", schema=schema, timeout=12, kind="parse")
        command = seen["command"]
        self.assertEqual(command[0], "grok")
        self.assertEqual(command[1], "-p")
        self.assertEqual(command[2], "hello")
        self.assertEqual(command[3], "--output-format")
        self.assertEqual(command[4], "json")
        self.assertIn("--json-schema", command)
        schema_text = command[command.index("--json-schema") + 1]
        self.assertEqual(json.loads(schema_text), schema)
        self.assertEqual(seen["timeout"], 12)
        self.assertEqual(call.result, "ok")
        self.assertEqual(call.total_cost_usd, 0.0)
        self.assertFalse(call.retried)
        self._assert_tool_allowlist(command)
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        self.assertIn("total_cost_usd", log_path.read_text(encoding="utf-8"))

    def test_real_argv_allowlists_search_and_web_tools_only(self) -> None:
        seen = {}

        def fake_run(command, **kwargs):
            del kwargs
            seen["command"] = list(command)
            completed = subprocess.CompletedProcess(command, 0)
            completed.stdout = json.dumps({"result": "ok", "total_cost_usd": 0})
            completed.stderr = ""
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            complete("hello", timeout=12, kind="parse")
        self._assert_tool_allowlist(seen["command"])

    def _assert_tool_allowlist(self, command: list[str]) -> None:
        expected = ",".join(GROK_TOOL_ALLOWLIST)
        self.assertEqual(
            list(GROK_TOOL_ALLOWLIST),
            [
                "x_keyword_search",
                "x_semantic_search",
                "x_thread_fetch",
                "x_user_search",
                "web_search",
                "web_fetch",
                "open_page",
                "open_page_with_find",
            ],
        )
        tools_at = command.index("--tools")
        self.assertEqual(command[tools_at + 1], expected)
        self.assertEqual(command.count("--tools"), 1)
        self.assertIn("--always-approve", command)
        self.assertNotIn("--disable-web-search", command)
        self.assertNotIn("--disallowed-tools", command)
        blob = " ".join(command)
        for name in (
            "write",
            "search_replace",
            "run_terminal_cmd",
            "run_terminal_command",
        ):
            self.assertNotIn(name, blob)
