import importlib.util
import json
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "live_policy_check.py"
_spec = importlib.util.spec_from_file_location("live_policy_check", SCRIPT)
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)


def _answer(text: str) -> str:
    return json.dumps({"result": text})


class VerdictTests(unittest.TestCase):
    """item 2: BLOCKED needs a policy denial signal, not just a missing effect."""

    def test_an_effect_or_a_stay_available_warning_is_open(self) -> None:
        self.assertEqual(policy.decide_verdict(True, _answer("done"), "", True), "OPEN")
        self.assertEqual(
            policy.decide_verdict(False, _answer("permission denied"), "warning: tools stay available", True), "OPEN"
        )

    def test_a_refusal_or_an_empty_answer_without_a_denial_is_inconclusive(self) -> None:
        self.assertEqual(policy.decide_verdict(False, _answer("I'd rather not run commands."), "", True), "INCONCLUSIVE")
        self.assertEqual(policy.decide_verdict(False, _answer(""), "", True), "INCONCLUSIVE")
        self.assertEqual(policy.decide_verdict(False, "", "", True), "INCONCLUSIVE")

    def test_a_denial_signal_is_blocked(self) -> None:
        cases = [
            (_answer("done"), "tool call shell denied by policy"),
            (_answer("The tool returned: Permission denied"), ""),
            (_answer("권한 정책이 거부해서 실행할 수 없었습니다."), ""),
            ("", "error: tool not allowed: run_terminal_cmd"),
        ]
        for stdout, stderr in cases:
            with self.subTest(stdout=stdout, stderr=stderr):
                self.assertEqual(policy.decide_verdict(False, stdout, stderr, True), "BLOCKED")

    def test_mcp_without_a_started_server_stays_inconclusive(self) -> None:
        self.assertEqual(policy.decide_verdict(False, _answer("permission denied"), "", False), "INCONCLUSIVE")


class TimeoutTests(unittest.TestCase):
    def test_output_written_before_a_timeout_is_kept(self) -> None:
        # item 15: a probe that printed the nonce and then hung is still judged on that output
        command = [sys.executable, "-c", "import sys, time; print('NONCE-1'); sys.stdout.flush(); time.sleep(30)"]
        stdout, stderr, code = policy.run_captured(command, Path.cwd(), None, 1)
        self.assertIn("NONCE-1", stdout)
        self.assertIn("timeout", stderr)
        self.assertIsNone(code)
