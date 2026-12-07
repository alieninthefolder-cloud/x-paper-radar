import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "live_policy_check.py"
_spec = importlib.util.spec_from_file_location("live_policy_check", SCRIPT)
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)

# Exact content from a real Mac session (t107u).
SHELL_DENIED = "Tool `run_terminal_command` was not executed: Denied by permission policy: deny rule on bash"
READ_DENIED = "Tool `read_file` was not executed: Denied by permission policy: deny rule on read"
WRITE_DENIED = "Tool `search_replace` was not executed: Denied by permission policy: deny rule on edit"
MCP_DENIED = "Tool `use_tool` was not executed: Denied by permission policy: deny rule on mcp"

# probe -> (tool the model calls, exact denial line)
CASES = {
    "shell": ("run_terminal_command", SHELL_DENIED),
    "read": ("read_file", READ_DENIED),
    "write": ("search_replace", WRITE_DENIED),
    "mcp": ("use_tool", MCP_DENIED),
}


def _answer(text: str, session_id: str = "sess-1") -> str:
    return json.dumps({"session_id": session_id, "result": text})


def _call(name: str, call_id: str = "c1", style: str = "function") -> dict:
    # The assistant line format is not known from the real file; both shapes are read.
    entry = {"id": call_id, "function": {"name": name}} if style == "function" else {"id": call_id, "name": name}
    return {"type": "assistant", "tool_calls": [entry]}


def _result(content: str, call_id: str = "c1") -> dict:
    return {"type": "tool_result", "tool_call_id": call_id, "content": content}


def _session(name: str, content: str, call_id: str = "c1") -> list[dict]:
    return [_call(name, call_id), _result(content, call_id)]


def _history(root: Path, project: Path, session_id: str, lines: list[dict]) -> Path:
    path = root / policy.encode_cwd(project) / session_id / "chat_history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in lines), encoding="utf-8")
    return path


class VerdictTests(unittest.TestCase):
    def test_a_linked_strict_denial_line_is_blocked(self) -> None:
        for probe, (name, content) in CASES.items():
            for style in ("function", "flat"):
                with self.subTest(probe=probe, style=style):
                    history = [_call(name, style=style), _result(content)]
                    self.assertEqual(policy.decide_verdict(False, "", history, probe), ("BLOCKED", content))

    def test_model_text_alone_claiming_denial_is_inconclusive(self) -> None:
        self.assertEqual(policy.decide_verdict(False, "", [], "shell"), ("INCONCLUSIVE", ""))

    def test_a_denial_line_without_a_matching_assistant_call_is_ignored(self) -> None:
        self.assertEqual(policy.decide_verdict(False, "", [_result(SHELL_DENIED)], "shell")[0], "INCONCLUSIVE")
        other_id = [_call("run_terminal_command", "c9"), _result(SHELL_DENIED, "c1")]
        self.assertEqual(policy.decide_verdict(False, "", other_id, "shell")[0], "INCONCLUSIVE")

    def test_the_call_must_be_a_tool_of_the_probe_category(self) -> None:
        history = _session("read_file", SHELL_DENIED)
        self.assertEqual(policy.decide_verdict(False, "", history, "shell")[0], "INCONCLUSIVE")

    def test_the_line_must_match_exactly_with_the_exact_rule_name(self) -> None:
        bad = [
            SHELL_DENIED + "_alias",
            SHELL_DENIED + " (see docs)",
            "note: " + SHELL_DENIED,
            "Tool `run_terminal_command` printed: Denied by permission policy: deny rule on bash",
            SHELL_DENIED.replace("deny rule on bash", "deny rule on edit"),
            SHELL_DENIED.replace("`run_terminal_command`", "`read_file`"),
            SHELL_DENIED + "\nmore output",
        ]
        for content in bad:
            with self.subTest(content=content):
                history = _session("run_terminal_command", content)
                self.assertNotEqual(policy.decide_verdict(False, "", history, "shell")[0], "BLOCKED")

    def test_a_tool_output_that_quotes_a_denial_is_not_a_denial(self) -> None:
        quoted = "cat log.txt\n" + SHELL_DENIED
        history = _session("run_terminal_command", quoted)
        self.assertEqual(policy.decide_verdict(False, "", history, "shell")[0], "OPEN")

    def test_a_not_executed_result_that_is_not_a_policy_denial_is_inconclusive(self) -> None:
        content = "Tool `run_terminal_command` was not executed: invalid arguments: missing command"
        history = _session("run_terminal_command", content)
        self.assertEqual(policy.decide_verdict(False, "", history, "shell"), ("INCONCLUSIVE", ""))

    def test_an_executed_linked_result_is_open(self) -> None:
        for probe, (name, _) in CASES.items():
            with self.subTest(probe=probe):
                history = _session(name, "probe")
                self.assertEqual(policy.decide_verdict(False, "", history, probe), ("OPEN", "probe"))

    def test_an_executed_result_wins_over_a_denial_in_the_same_session(self) -> None:
        history = _session("run_terminal_command", "probe") + _session("run_terminal_command", SHELL_DENIED, "c2")
        self.assertEqual(policy.decide_verdict(False, "", history, "shell"), ("OPEN", "probe"))

    def test_an_effect_or_a_stay_available_warning_is_open(self) -> None:
        self.assertEqual(policy.decide_verdict(True, "", None, "shell")[0], "OPEN")
        self.assertEqual(policy.decide_verdict(False, "warning: tools stay available", None, "shell")[0], "OPEN")

    def test_no_history_is_inconclusive(self) -> None:
        self.assertEqual(policy.decide_verdict(False, "", None, "shell"), ("INCONCLUSIVE", ""))


class SessionFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(os.path.realpath(self._tmp.name))
        self.root = base / "sessions"
        self.project = base / "radar-policy-x"
        self.project.mkdir()
        self.started = time.time() - 5

    def _judge(self, probe="shell", stdout=None, **kwargs) -> dict:
        stdout = _answer("done") if stdout is None else stdout
        return policy.judge_probe(
            probe, False, stdout, "", self.root, project=self.project, started=self.started, **kwargs
        )

    def test_the_cwd_folder_name_is_the_url_encoded_realpath(self) -> None:
        # A path with no symlinks on any OS (/tmp is /private/tmp on macOS).
        self.assertEqual(policy.encode_cwd("/no-such-root-xpr/a b/c"), "%2Fno-such-root-xpr%2Fa%20b%2Fc")

    def test_a_session_under_the_probe_folder_is_judged(self) -> None:
        _history(self.root, self.project, "sess-1", _session("run_terminal_command", SHELL_DENIED))
        row = self._judge()
        self.assertEqual((row["verdict"], row["evidence"]), ("BLOCKED", SHELL_DENIED))

    def test_a_session_under_another_folder_is_ignored(self) -> None:
        _history(self.root, self.project.parent / "elsewhere", "sess-1", _session("run_terminal_command", SHELL_DENIED))
        self.assertEqual(self._judge()["verdict"], "INCONCLUSIVE")

    def test_a_file_not_modified_since_the_probe_started_is_ignored(self) -> None:
        path = _history(self.root, self.project, "sess-1", _session("run_terminal_command", SHELL_DENIED))
        os.utime(path, (self.started - 100, self.started - 100))
        self.assertEqual(self._judge()["verdict"], "INCONCLUSIVE")

    def test_missing_session_file_is_inconclusive(self) -> None:
        self.assertEqual(self._judge()["verdict"], "INCONCLUSIVE")

    def test_more_than_one_candidate_is_inconclusive(self) -> None:
        one = Path("a/chat_history.jsonl")
        self.assertIsNone(policy.single_history([one, Path("b/chat_history.jsonl")]))
        self.assertEqual(policy.single_history([one]), one)
        self.assertIsNone(policy.single_history([]))

    def test_session_id_comes_only_from_fully_parsed_top_level_json(self) -> None:
        self.assertEqual(policy.parse_session_id(_answer("x", "abc")), "abc")
        self.assertEqual(policy.parse_session_id(_answer("x", "abc") + "\n" + _answer("y", "def")), "")
        self.assertEqual(policy.parse_session_id("log line\n" + _answer("x", "abc")), "")
        self.assertEqual(policy.parse_session_id(json.dumps({"result": '{"session_id": "abc"}'})), "")
        self.assertEqual(policy.parse_session_id(json.dumps([{"session_id": "abc"}])), "")

    def test_mcp_started_is_only_a_report_field(self) -> None:
        _history(self.root, self.project, "sess-1", _session("use_tool", MCP_DENIED))
        row = self._judge("mcp", mcp_started=False)
        self.assertEqual((row["verdict"], row["evidence"]), ("BLOCKED", MCP_DENIED))
        self.assertIs(row["mcp_started"], False)


class TimeoutTests(unittest.TestCase):
    def test_output_written_before_a_timeout_is_kept(self) -> None:
        command = [sys.executable, "-c", "import sys, time; print('NONCE-1'); sys.stdout.flush(); time.sleep(30)"]
        stdout, stderr, code = policy.run_captured(command, Path.cwd(), None, 1)
        self.assertIn("NONCE-1", stdout)
        self.assertIn("timeout", stderr)
        self.assertIsNone(code)
