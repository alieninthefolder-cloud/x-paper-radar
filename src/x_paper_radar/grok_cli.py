import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from x_paper_radar.paths import runs_dir

DEFAULT_TIMEOUT_SECONDS = 300.0

GROK_TOOL_ALLOWLIST = (
    "x_keyword_search",
    "x_semantic_search",
    "x_thread_fetch",
    "x_user_search",
    "web_search",
    "web_fetch",
    "open_page",
    "open_page_with_find",
)

_script_path: str | None = None
_script_index = 0


class GrokCLIError(RuntimeError):
    pass


@dataclass(frozen=True)
class GrokCall:
    result: str
    total_cost_usd: float | None
    retried: bool
    raw: dict


def reset_fake_state() -> None:
    global _script_path, _script_index
    _script_path = None
    _script_index = 0


def fixtures_dir() -> Path:
    override = os.environ.get("RADAR_FIXTURES_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def complete(
    prompt: str,
    *,
    schema: dict | None = None,
    timeout: float | None = None,
    kind: str = "grok",
) -> GrokCall:
    if timeout is None:
        timeout = float(os.environ.get("RADAR_GROK_TIMEOUT", DEFAULT_TIMEOUT_SECONDS))
    retried = False
    parsed = _parse_envelope(_invoke(prompt, schema, timeout))
    if parsed is None:
        retried = True
        parsed = _parse_envelope(_invoke(prompt, schema, timeout))
        if parsed is None:
            raise GrokCLIError(
                "Grok CLI output was not JSON with a string result after one retry"
            )
    result, cost, raw = parsed
    call = GrokCall(result=result, total_cost_usd=cost, retried=retried, raw=raw)
    _log_call(call, kind)
    return call


def parse_result_json(result: str) -> dict | list:
    text = _strip_fence(result.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GrokCLIError("Grok result was not JSON") from exc
    if not isinstance(data, (dict, list)):
        raise GrokCLIError("Grok result JSON was not an object or a list")
    return data


def structured_payload(call: GrokCall) -> dict | list:
    try:
        return parse_result_json(call.result)
    except GrokCLIError:
        structured = call.raw.get("structured_output")
        if isinstance(structured, dict):
            return structured
        if isinstance(structured, str):
            return parse_result_json(structured)
        raise


def _invoke(prompt: str, schema: dict | None, timeout: float) -> str:
    if os.environ.get("RADAR_FAKE_GROK") == "1":
        return _fake_stdout(prompt)
    return _real_stdout(prompt, schema, timeout)


def _fake_stdout(prompt: str) -> str:
    global _script_path, _script_index
    script = os.environ.get("RADAR_FAKE_SCRIPT")
    if script:
        path = str(Path(script).resolve())
        if path != _script_path:
            _script_path = path
            _script_index = 0
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        responses = payload["responses"]
        if _script_index >= len(responses):
            raise GrokCLIError("fake grok script ran out of responses")
        item = responses[_script_index]
        _script_index += 1
        if isinstance(item, str):
            return item
        return json.dumps(item)
    if "TASK: find" in prompt:
        name = "grok_find.json"
    elif "TASK: draft" in prompt:
        name = "grok_draft.json"
    else:
        name = "grok_default.json"
    return (fixtures_dir() / name).read_text(encoding="utf-8")


def _real_stdout(prompt: str, schema: dict | None, timeout: float) -> str:
    command = [
        "grok",
        "-p",
        prompt,
        "--output-format",
        "json",
        "--always-approve",
        "--tools",
        ",".join(GROK_TOOL_ALLOWLIST),
    ]
    if schema is not None:
        command.extend(["--json-schema", json.dumps(schema, ensure_ascii=False)])
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GrokCLIError(f"grok timed out after {timeout} seconds") from exc
    except FileNotFoundError as exc:
        raise GrokCLIError("grok CLI was not found on PATH") from exc
    return completed.stdout or ""


def _parse_envelope(raw_text: str) -> tuple[str, float | None, dict] | None:
    text = raw_text.strip().lstrip("\ufeff")
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    result = data.get("result")
    if not isinstance(result, str):
        return None
    cost = data.get("total_cost_usd", None)
    if cost is None:
        return result, None, data
    try:
        return result, float(cost), data
    except (TypeError, ValueError):
        return None


def _strip_fence(text: str) -> str:
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _log_call(call: GrokCall, kind: str) -> None:
    directory = runs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "total_cost_usd": call.total_cost_usd,
        "retried": call.retried,
    }
    with (directory / "grok_log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
