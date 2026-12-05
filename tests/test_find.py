import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from x_paper_radar.find_cmd import run_find
from x_paper_radar.prompts import UNTRUSTED_DATA_GUARD, find_prompt

from tests.support import RootCase

ROOT = Path(__file__).resolve().parents[1]


class FindTests(RootCase):
    def test_prompt_has_injection_guard(self) -> None:
        prompt = find_prompt(48, 10, "LLM agents")
        self.assertIn(UNTRUSTED_DATA_GUARD, prompt)
        self.assertIn("TASK: find", prompt)
        self.assertIn("x_keyword_search", prompt)
        self.assertIn("LLM agents", prompt)

    def test_find_saves_deduped_candidates_from_fake_grok(self) -> None:
        os.environ["RADAR_FAKE_GROK"] = "1"
        code = run_find(48, 10, "LLM agents")
        self.assertEqual(code, 0)
        path = self.root / "runs" / date.today().isoformat() / "candidates.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["hours"], 48)
        self.assertEqual(document["topic"], "LLM agents")
        self.assertEqual(
            [item["arxiv_id"] for item in document["items"]],
            ["2401.00001", "2401.00002v3"],
        )
        self.assertEqual(document["items"][0]["post_claim"], "We solved agents.")
        self.assertEqual(document["items"][0]["likes"], 10)
        log_path = self.root / "runs" / date.today().isoformat() / "grok_log.jsonl"
        self.assertIn("total_cost_usd", log_path.read_text(encoding="utf-8"))

    def test_module_entrypoint(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["RADAR_ROOT"] = str(self.root)
        env["RADAR_FAKE_GROK"] = "1"
        env.pop("RADAR_FAKE_SCRIPT", None)
        completed = subprocess.run(
            [sys.executable, "-m", "x_paper_radar", "find", "--hours", "24", "--limit", "10"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        path = self.root / "runs" / date.today().isoformat() / "candidates.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["hours"], 24)
        self.assertIn("2401.00001", completed.stdout)
        self.assertNotIn("not-an-id", completed.stdout)
