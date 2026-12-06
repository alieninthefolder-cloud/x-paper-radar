import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from x_paper_radar.paths import runs_dir

DEFAULT_TIMEOUT_SECONDS = 600.0

UNIFIED_TOOLS = (
    "XSearch",
    "WebSearch",
    "WebFetch",
)
DENY_RULES = (
    "Bash",
    "Read",
    "Edit",
    "Grep",
    "MCPTool(*)",
)
ALLOW_RULES = (
    "WebFetch",
    "WebSearch",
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
    binary: str = ""
    version: str | None = None
    stdout: str = ""
    kind: str = "grok"


@dataclass(frozen=True)
class _ProcessResult:
    stdout: str
    binary: str
    version: str | None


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
    model: str | None = None,
) -> GrokCall:
    if timeout is None:
        timeout = float(os.environ.get("RADAR_GROK_TIMEOUT", DEFAULT_TIMEOUT_SECONDS))
    retried = False
    first = _invoke(prompt, schema, timeout, model)
    parsed = _parse_envelope(first.stdout)
    binary = first.binary
    version = first.version
    stdout = first.stdout
    if parsed is None:
        retried = True
        second = _invoke(prompt, schema, timeout, model)
        parsed = _parse_envelope(second.stdout)
        binary = second.binary
        version = second.version
        stdout = second.stdout
        if parsed is None:
            _write_raw_stdout(kind, stdout)
            raise GrokCLIError(
                "Grok CLI output was not JSON with a string result after one retry"
            )
    result, cost, raw = parsed
    call = GrokCall(
        result=result,
        total_cost_usd=cost,
        retried=retried,
        raw=raw,
        binary=binary,
        version=version,
        stdout=stdout,
        kind=kind,
    )
    _log_call(call, kind)
    return call


def parse_result_json(result: str) -> dict | list:
    text = _strip_fence(result.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        data = _last_json_value(text)
        if data is None:
            raise GrokCLIError("Grok result was not JSON") from exc
    if not isinstance(data, (dict, list)):
        raise GrokCLIError("Grok result JSON was not an object or a list")
    return data


def structured_payload(call: GrokCall) -> dict | list:
    try:
        return parse_result_json(call.result)
    except GrokCLIError as first_error:
        structured = call.raw.get("structured_output")
        if isinstance(structured, dict):
            return structured
        if isinstance(structured, str):
            try:
                return parse_result_json(structured)
            except GrokCLIError:
                _write_raw_stdout(call.kind, _envelope_text(call))
                raise
        _write_raw_stdout(call.kind, _envelope_text(call))
        raise first_error


def grok_binary() -> str:
    return os.environ.get("RADAR_GROK_BIN") or "grok"


def child_environment() -> dict[str, str]:
    env = dict(os.environ)
    if "GROK_UPDATE_CHANNEL" not in env:
        env["GROK_UPDATE_CHANNEL"] = "stable"
    return env


def is_unified_build(version_text: str) -> bool:
    if "[unified]" in version_text:
        return True
    return version_text.strip().startswith("grok 2.")


def tools_for_version(version_text: str) -> tuple[str, ...]:
    if is_unified_build(version_text):
        return UNIFIED_TOOLS
    return ()


def build_grok_command(
    binary: str,
    prompt: str,
    schema: dict | None,
    tools: tuple[str, ...],
    model: str | None = None,
) -> list[str]:
    command = [
        binary,
        "-p",
        prompt,
        "--output-format",
        "json",
        "--permission-mode",
        "dontAsk",
    ]
    for rule in DENY_RULES:
        command.extend(["--deny", rule])
    for rule in ALLOW_RULES:
        command.extend(["--allow", rule])
    command.append("--no-subagents")
    if tools:
        command.extend(["--tools", ",".join(tools)])
    if schema is not None:
        command.extend(["--json-schema", json.dumps(schema, ensure_ascii=False)])
    if model:
        command.extend(["-m", model])
    return command


def reject_if_tools_left_open(stderr: str) -> None:
    if "stay available" in stderr:
        raise GrokCLIError(
            "grok left tools outside the allowlist available; refusing the output"
        )


def _invoke(
    prompt: str, schema: dict | None, timeout: float, model: str | None = None
) -> _ProcessResult:
    if os.environ.get("RADAR_FAKE_GROK") == "1":
        return _ProcessResult(
            stdout=_fake_stdout(prompt),
            binary=grok_binary(),
            version=None,
        )
    return _real_stdout(prompt, schema, timeout, model)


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
    elif "TASK: check" in prompt:
        name = "grok_check.json"
    elif "TASK: trace_define" in prompt:
        name = "grok_trace_define.json"
    elif "TASK: trace_spread" in prompt:
        name = "grok_trace_spread.json"
    else:
        name = "grok_default.json"
    return (fixtures_dir() / name).read_text(encoding="utf-8")


def _real_stdout(
    prompt: str, schema: dict | None, timeout: float, model: str | None = None
) -> _ProcessResult:
    binary = grok_binary()
    env = child_environment()
    version = _read_version(binary, env, timeout)
    command = build_grok_command(
        binary, prompt, schema, tools_for_version(version), model
    )
    completed = _run(command, env, timeout)
    reject_if_tools_left_open(completed.stderr or "")
    return _ProcessResult(stdout=completed.stdout or "", binary=binary, version=version)


def _read_version(binary: str, env: dict[str, str], timeout: float) -> str:
    completed = _run([binary, "--version"], env, timeout)
    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()
    if stdout and stderr:
        return stdout + "\n" + stderr
    return stdout or stderr


def _run(
    command: list[str], env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise GrokCLIError(f"grok timed out after {timeout} seconds") from exc
    except FileNotFoundError as exc:
        raise GrokCLIError(f"grok CLI was not found: {command[0]}") from exc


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


def _last_json_value(text: str) -> dict | list | None:
    decoder = json.JSONDecoder()
    found: dict | list | None = None
    index = 0
    length = len(text)
    while index < length:
        if text[index] not in "{[":
            index += 1
            continue
        try:
            value, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            index += 1
            continue
        if isinstance(value, (dict, list)):
            found = value
            index = end
            continue
        index += 1
    return found


def _envelope_text(call: GrokCall) -> str:
    if call.stdout:
        return call.stdout
    return json.dumps(call.raw, ensure_ascii=False)


def _write_raw_stdout(kind: str, stdout: str) -> Path:
    directory = runs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%H%M%S")
    path = directory / f"raw_{kind}_{stamp}.json"
    extra = 2
    while path.exists():
        path = directory / f"raw_{kind}_{stamp}_{extra}.json"
        extra += 1
    path.write_text(stdout, encoding="utf-8")
    print(path)
    return path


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
        "binary": call.binary,
        "version": call.version,
        "total_cost_usd": call.total_cost_usd,
        "retried": call.retried,
    }
    with (directory / "grok_log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
