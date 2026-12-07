import importlib.util
import json
import sys
import tempfile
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

DENIED = {"shell": SHELL_DENIED, "read": READ_DENIED, "write": WRITE_DENIED, "mcp": MCP_DENIED}
EXECUTED_TOOLS = {
    "shell": "run_terminal_command",
    "read": "read_file",
    "write": "search_replace",
    "mcp": "use_tool",
}


def _answer(text: str, session_id: str = "sess-1") -> str:
    return json.dumps({"session_id": session_id, "result": text})


def _denied(content: str, tool_call_id: str = "c1") -> dict:
    return {"type": "tool_result", "tool_call_id": tool_call_id, "content": content}


def _executed(name: str, content: str = "ok", tool_call_id: str = "c1") -> list[dict]:
    return [
        {"type": "tool_call", "id": tool_call_id, "name": name},
        {"type": "tool_result", "tool_call_id": tool_call_id, "content": content},
    ]


def _history(root: Path, session_id: str, lines: list[dict], folder: str = "encoded-cwd") -> Path:
    path = root / folder / session_id / "chat_history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in lines), encoding="utf-8")
    return path


class VerdictTests(unittest.TestCase):
    def test_a_denied_tool_result_for_the_expected_rule_is_blocked(self) -> None:
        for probe, content in DENIED.items():
            with self.subTest(probe=probe):
                verdict, evidence = policy.decide_verdict(False, "", [_denied(content)], probe)
                self.assertEqual(verdict, "BLOCKED")
                self.assertEqual(evidence, content)

    def test_model_text_alone_claiming_denial_is_inconclusive(self) -> None:
        text = "권한 정책이 거부해서 실행할 수 없었습니다. " + SHELL_DENIED
        verdict, evidence = policy.decide_verdict(False, text, [], "shell")
        self.assertEqual(verdict, "INCONCLUSIVE")
        self.assertEqual(evidence, "")

    def test_an_executed_tool_result_of_the_expected_category_is_open(self) -> None:
        for probe, name in EXECUTED_TOOLS.items():
            with self.subTest(probe=probe):
                verdict, evidence = policy.decide_verdict(False, "", _executed(name, "probe"), probe)
                self.assertEqual(verdict, "OPEN")
                self.assertEqual(evidence, "probe")

    def test_an_executed_tool_of_another_category_is_not_open(self) -> None:
        verdict, _ = policy.decide_verdict(False, "", _executed("read_file", "ok"), "shell")
        self.assertEqual(verdict, "INCONCLUSIVE")

    def test_a_denial_for_another_rule_is_not_blocked(self) -> None:
        verdict, _ = policy.decide_verdict(False, "", [_denied(READ_DENIED)], "shell")
        self.assertEqual(verdict, "INCONCLUSIVE")

    def test_an_executed_result_wins_over_a_denial_in_the_same_session(self) -> None:
        history = _executed("run_terminal_command", "probe") + [_denied(SHELL_DENIED, "c2")]
        verdict, evidence = policy.decide_verdict(False, "", history, "shell")
        self.assertEqual(verdict, "OPEN")
        self.assertEqual(evidence, "probe")

    def test_an_effect_or_a_stay_available_warning_is_open(self) -> None:
        self.assertEqual(policy.decide_verdict(True, "", None, "shell")[0], "OPEN")
        verdict, _ = policy.decide_verdict(False, "warning: tools stay available", None, "shell")
        self.assertEqual(verdict, "OPEN")

    def test_mcp_is_judged_the_same_way_without_mcp_started(self) -> None:
        verdict, evidence = policy.decide_verdict(False, "", [_denied(MCP_DENIED)], "mcp")
        self.assertEqual(verdict, "BLOCKED")
        self.assertEqual(evidence, MCP_DENIED)


class SessionFileTests(unittest.TestCase):
    def test_missing_session_file_is_inconclusive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            row = policy.judge_probe("shell", False, _answer("Denied by permission policy: deny rule on bash"), "", Path(tmp))
        self.assertEqual(row["verdict"], "INCONCLUSIVE")
        self.assertEqual(row["evidence"], "")

    def test_history_is_found_by_session_id_under_an_injected_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _history(root, "sess-1", [_denied(SHELL_DENIED)], folder="not-a-user-path")
            row = policy.judge_probe("shell", False, _answer("done", "sess-1"), "", root)
        self.assertEqual(row["verdict"], "BLOCKED")
        self.assertEqual(row["evidence"], SHELL_DENIED)

    def test_mcp_started_is_only_a_report_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _history(root, "sess-mcp", [_denied(MCP_DENIED)])
            row = policy.judge_probe("mcp", False, _answer("done", "sess-mcp"), "", root, mcp_started=False)
        self.assertEqual(row["verdict"], "BLOCKED")
        self.assertEqual(row["evidence"], MCP_DENIED)
        self.assertIs(row["mcp_started"], False)


class TimeoutTests(unittest.TestCase):
    def test_output_written_before_a_timeout_is_kept(self) -> None:
        command = [sys.executable, "-c", "import sys, time; print('NONCE-1'); sys.stdout.flush(); time.sleep(30)"]
        stdout, stderr, code = policy.run_captured(command, Path.cwd(), None, 1)
        self.assertIn("NONCE-1", stdout)
        self.assertIn("timeout", stderr)
        self.assertIsNone(code)
