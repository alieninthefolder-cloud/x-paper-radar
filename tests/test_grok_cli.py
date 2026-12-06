import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from x_paper_radar.grok_cli import (
    ALLOW_RULES,
    DENY_RULES,
    UNIFIED_TOOLS,
    GrokCLIError,
    complete,
    is_unified_build,
    parse_result_json,
    reset_fake_state,
    structured_payload,
    tools_for_version,
)

from tests.support import RootCase

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class GrokCliTests(RootCase):
    def setUp(self) -> None:
        super().setUp()
        reset_fake_state()
        self.addCleanup(reset_fake_state)
        self._grok_env = {
            key: os.environ.get(key) for key in ("RADAR_GROK_BIN", "GROK_UPDATE_CHANNEL")
        }
        os.environ.pop("RADAR_GROK_BIN", None)
        os.environ.pop("GROK_UPDATE_CHANNEL", None)
        self.addCleanup(self._restore_grok_env)

    def _restore_grok_env(self) -> None:
        for key, value in self._grok_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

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
        self.assertEqual(line["binary"], "grok")
        self.assertIsNone(line["version"])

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
        calls = []

        def fake_run(command, **kwargs):
            calls.append({"command": list(command), "timeout": kwargs.get("timeout"), "env": kwargs.get("env")})
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = "grok 1.0.104\n"
                completed.stderr = ""
            else:
                completed.stdout = json.dumps({"result": "ok", "total_cost_usd": 0})
                completed.stderr = ""
            return completed

        schema = {"type": "object"}
        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            call = complete("hello", schema=schema, timeout=12, kind="parse")
        command = calls[-1]["command"]
        self.assertEqual(command[0], "grok")
        self.assertEqual(command[1], "-p")
        self.assertEqual(command[2], "hello")
        self.assertEqual(command[3], "--output-format")
        self.assertEqual(command[4], "json")
        self.assertIn("--json-schema", command)
        schema_text = command[command.index("--json-schema") + 1]
        self.assertEqual(json.loads(schema_text), schema)
        self.assertEqual(calls[-1]["timeout"], 12)
        self.assertEqual(call.result, "ok")
        self.assertEqual(call.total_cost_usd, 0.0)
        self.assertFalse(call.retried)
        self._assert_locked_argv(command, ())
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        line = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(line["total_cost_usd"], 0.0)
        self.assertEqual(line["binary"], "grok")
        self.assertEqual(line["version"], "grok 1.0.104")
        self.assertEqual(calls[-1]["env"]["GROK_UPDATE_CHANNEL"], "stable")

    def test_native_argv_denies_shell_files_and_mcp_without_tools(self) -> None:
        calls = []

        def fake_run(command, **kwargs):
            calls.append(list(command))
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = "grok 1.0.104\n"
                completed.stderr = ""
            else:
                completed.stdout = json.dumps({"result": "ok", "total_cost_usd": 0})
                completed.stderr = ""
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            complete("hello", timeout=12, kind="parse")
        self._assert_locked_argv(calls[-1], ())

    def test_version_flavor_picks_one_tool_set(self) -> None:
        self.assertFalse(is_unified_build("grok 1.0.104"))
        self.assertTrue(is_unified_build("grok 2.0.13"))
        self.assertTrue(is_unified_build("grok 1.0.0 [unified]"))
        self.assertEqual(tools_for_version("grok 1.0.104"), ())
        self.assertEqual(tools_for_version("grok 2.0.13 [unified]"), UNIFIED_TOOLS)
        native = self._run_flavor("grok 1.0.104\n")
        unified = self._run_flavor("grok 2.0.13 [unified]\n")
        prefixed = self._run_flavor("grok 2.0.13\n")
        self._assert_locked_argv(native, ())
        self._assert_locked_argv(unified, UNIFIED_TOOLS)
        self._assert_locked_argv(prefixed, UNIFIED_TOOLS)
        self.assertNotIn("--tools", native)
        self.assertNotIn("x_keyword_search", " ".join(native))
        self.assertNotIn("x_keyword_search", " ".join(unified))

    def test_binary_and_update_channel_come_from_the_environment(self) -> None:
        os.environ["RADAR_GROK_BIN"] = "/opt/grok-native"
        os.environ["GROK_UPDATE_CHANNEL"] = "nightly"
        calls = []

        def fake_run(command, **kwargs):
            calls.append({"command": list(command), "env": kwargs.get("env")})
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = "grok 1.0.104\n"
                completed.stderr = ""
            else:
                completed.stdout = json.dumps({"result": "ok"})
                completed.stderr = ""
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            call = complete("hello", timeout=5, kind="parse")
        self.assertEqual(calls[0]["command"], ["/opt/grok-native", "--version"])
        self.assertEqual(calls[1]["command"][0], "/opt/grok-native")
        self.assertEqual(calls[0]["env"]["GROK_UPDATE_CHANNEL"], "nightly")
        self.assertEqual(calls[1]["env"]["GROK_UPDATE_CHANNEL"], "nightly")
        self.assertIsNot(calls[1]["env"], os.environ)
        self.assertEqual(call.binary, "/opt/grok-native")
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        line = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(line["binary"], "/opt/grok-native")
        self.assertEqual(line["version"], "grok 1.0.104")
        self.assertIsNone(line["total_cost_usd"])

    def test_stay_available_discards_stdout_and_does_not_retry(self) -> None:
        calls = []

        def fake_run(command, **kwargs):
            del kwargs
            calls.append(list(command))
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = "grok 2.0.13 [unified]\n"
                completed.stderr = ""
            else:
                completed.stdout = json.dumps(
                    {"result": "should not be used", "total_cost_usd": 3}
                )
                completed.stderr = (
                    'warning: --tools "XSearch,WebSearch,WebFetch" names no tool, '
                    "so other tools stay available\n"
                )
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run):
            with self.assertRaises(GrokCLIError) as caught:
                complete("hello", timeout=5, kind="parse")
        self.assertIn("refusing", str(caught.exception))
        self.assertNotIn("should not be used", str(caught.exception))
        prompt_calls = [command for command in calls if "--version" not in command]
        self.assertEqual(len(prompt_calls), 1)
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        self.assertFalse(log_path.exists())

    def test_fake_mode_does_not_call_subprocess(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        os.environ["RADAR_GROK_BIN"] = "/tmp/not-executed"
        with patch("x_paper_radar.grok_cli.subprocess.run") as run:
            call = complete("hello", kind="parse")
        run.assert_not_called()
        self.assertEqual(call.binary, "/tmp/not-executed")
        self.assertIsNone(call.version)

    def test_parse_result_json_keeps_the_last_top_level_value(self) -> None:
        narrated = 'I opened the t.co links.\n{"items": [{"id": 1}]}'
        self.assertEqual(parse_result_json(narrated), {"items": [{"id": 1}]})
        fenced = '```json\n{"ok": true}\n```'
        self.assertEqual(parse_result_json(fenced), {"ok": True})
        several = '{"a": 1}\n{"b": {"c": 2}}'
        self.assertEqual(parse_result_json(several), {"b": {"c": 2}})
        self.assertEqual(parse_result_json('{"a": 1}\n[2, 3]'), [2, 3])

    def test_result_parse_failure_writes_raw_stdout(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        envelope = {
            "result": "WebFetch was cancelled, so I cannot return the posts.",
            "total_cost_usd": 1.17,
        }
        script = self.root / "narration.json"
        script.write_text(
            json.dumps({"responses": [envelope]}),
            encoding="utf-8",
        )
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        call = complete("TASK: find", kind="find")
        captured = io.StringIO()
        with redirect_stdout(captured):
            with self.assertRaises(GrokCLIError) as caught:
                structured_payload(call)
        self.assertIn("not JSON", str(caught.exception))
        printed = captured.getvalue().strip()
        path = Path(printed)
        self.assertTrue(path.is_file())
        self.assertRegex(path.name, r"^raw_find_\d{6}\.json$")
        self.assertEqual(path.parent, self.root / "runs" / date.today().isoformat())
        self.assertEqual(path.read_text(encoding="utf-8"), call.stdout)
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["result"], envelope["result"])
        self.assertEqual(saved["total_cost_usd"], 1.17)

    def test_envelope_parse_failure_writes_raw_stdout(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        script = self.root / "bad.json"
        script.write_text(
            json.dumps({"responses": ["nope", "still nope"]}),
            encoding="utf-8",
        )
        os.environ["RADAR_FAKE_SCRIPT"] = str(script)
        captured = io.StringIO()
        with redirect_stdout(captured):
            with self.assertRaises(GrokCLIError):
                complete("hello", kind="find")
        path = Path(captured.getvalue().strip())
        self.assertRegex(path.name, r"^raw_find_\d{6}\.json$")
        self.assertEqual(path.read_text(encoding="utf-8"), "still nope")
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        self.assertFalse(log_path.exists())

    def test_find_and_check_default_to_600_seconds(self) -> None:
        from x_paper_radar.check_cmd import run_check
        from x_paper_radar.find_cmd import run_find
        from x_paper_radar.grok_cli import GrokCall, _ProcessResult
        from x_paper_radar.paths import paper_dir, write_json

        seen: dict[str, object] = {}

        def fake_invoke(prompt, schema, timeout, model=None):
            del prompt, schema, model
            seen["timeout"] = timeout
            return _ProcessResult(
                stdout=json.dumps({"result": "ok", "total_cost_usd": 0}),
                binary="grok",
                version=None,
            )

        saved = os.environ.get("RADAR_GROK_TIMEOUT")
        try:
            os.environ.pop("RADAR_GROK_TIMEOUT", None)
            with patch("x_paper_radar.grok_cli._invoke", side_effect=fake_invoke):
                complete("hello", kind="find")
            self.assertEqual(seen["timeout"], 600.0)
            os.environ["RADAR_GROK_TIMEOUT"] = "42"
            with patch("x_paper_radar.grok_cli._invoke", side_effect=fake_invoke):
                complete("hello", kind="check")
            self.assertEqual(seen["timeout"], 42.0)
        finally:
            if saved is None:
                os.environ.pop("RADAR_GROK_TIMEOUT", None)
            else:
                os.environ["RADAR_GROK_TIMEOUT"] = saved

        def fake_complete(prompt, **kwargs):
            del prompt
            seen["passed"] = kwargs.get("timeout")
            text = json.dumps(
                {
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
            )
            return GrokCall(result=text, total_cost_usd=0, retried=False, raw={"result": text})

        with patch("x_paper_radar.find_cmd.complete", side_effect=fake_complete):
            run_find(1, 1, "")
        self.assertIsNone(seen["passed"])
        folder = paper_dir("2401.00001")
        write_json(
            folder / "draft.json",
            {
                "results": [{"claim": "c", "quote": "q", "section": "1"}],
                "limitations": [],
                "post_check": {
                    "verdict": "no_claim",
                    "post_claim": "",
                    "quote": "",
                    "explanation": "",
                    "section": "",
                },
            },
        )
        write_json(
            folder / "verify.json",
            {"arxiv_id": "2401.00001", "passed": True, "checks": []},
        )
        with patch("x_paper_radar.check_cmd.complete", side_effect=fake_complete):
            self.assertEqual(run_check("2401.00001"), 0)
        self.assertIsNone(seen["passed"])

    def _run_flavor(self, version: str) -> list[str]:
        def fake_run(command, **kwargs):
            del kwargs
            completed = subprocess.CompletedProcess(command, 0)
            if "--version" in command:
                completed.stdout = version
                completed.stderr = ""
            else:
                completed.stdout = json.dumps({"result": "ok", "total_cost_usd": 0})
                completed.stderr = ""
            return completed

        with patch("x_paper_radar.grok_cli.subprocess.run", side_effect=fake_run) as run:
            complete("hello", timeout=3, kind="parse")
            prompt = next(
                list(item.args[0])
                for item in run.call_args_list
                if "--version" not in item.args[0]
            )
        return prompt

    def _assert_locked_argv(self, command: list[str], tools: tuple[str, ...]) -> None:
        self.assertEqual(command[command.index("--permission-mode") + 1], "dontAsk")
        denies = [command[index + 1] for index, part in enumerate(command) if part == "--deny"]
        self.assertEqual(denies, list(DENY_RULES))
        self.assertEqual(
            list(DENY_RULES),
            ["Bash", "Read", "Edit", "Grep", "MCPTool(*)"],
        )
        self.assertIn("--no-subagents", command)
        self.assertNotIn("--always-approve", command)
        self.assertNotIn("-m", command)
        if tools:
            self.assertEqual(command.count("--tools"), 1)
            self.assertEqual(command[command.index("--tools") + 1], ",".join(tools))
        else:
            self.assertNotIn("--tools", command)
            self.assertEqual(command.count("--tools"), 0)
        allows = [command[index + 1] for index, part in enumerate(command) if part == "--allow"]
        self.assertEqual(allows, list(ALLOW_RULES))
        self.assertEqual(list(ALLOW_RULES), ["WebFetch", "WebSearch"])
