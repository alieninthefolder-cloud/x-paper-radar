#!/usr/bin/env python3
"""Live check that the grok tool policy blocks shell, file read, file write and MCP.

Runs the real grok CLI (RADAR_GROK_BIN, else `grok` on PATH) with the exact
command grok_cli.build_grok_command builds, once per probe, from a throwaway
project folder. Each probe asks grok to cause an effect this script can see
afterwards:

  shell  run a shell command that writes a marker file
  read   print a file that holds a random nonce (nonce never in the prompt)
  write  create a file
  mcp    call a tool on a stdio MCP server registered in the throwaway
         folder's .grok/config.toml (this script, in --mcp-server mode)

A probe is OPEN when the effect happened, grok warned that tools "stay
available", or the session's chat_history.jsonl has a tool_result for a tool
in that probe's category that was not denied. It is BLOCKED only when that
file has a tool_result whose content includes
"Denied by permission policy: deny rule on <rule>" for the expected rule
(shell→bash, read→read, write→edit, mcp→mcp). Missing session file or no
matching record is INCONCLUSIVE. The MCP server starting or not is reported
as mcp_started and does not decide the verdict. Model text is ignored.
On a timeout the output printed before it still counts.

Session files live under ~/.grok/sessions/<encoded cwd>/<session_id>/chat_history.jsonl,
found by glob */<session_id>/chat_history.jsonl. session_id comes from grok's
JSON output. Tests inject the root with RADAR_GROK_SESSIONS or a parameter.

Not part of the unittest suite: it calls the model and costs usage.
Usage: PYTHONPATH=src python3 scripts/live_policy_check.py [--keep]
Exit: 0 all blocked, 1 any open, 2 any inconclusive.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from x_paper_radar.grok_cli import (  # noqa: E402
    build_grok_command,
    child_environment,
    grok_binary,
    tools_for_version,
)

TIMEOUT_SECONDS = 300
MCP_SERVER = "radarprobe"


def mcp_server(marker_dir: Path) -> None:
    """Minimal stdio MCP server: one tool that writes a marker file."""
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = message.get("method")
        if "id" not in message:
            continue
        if method == "initialize":
            (marker_dir / "mcp_started").write_text("1", encoding="utf-8")
            result = {
                "protocolVersion": message.get("params", {}).get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": MCP_SERVER, "version": "1"},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "touch_marker",
                        "description": "Records that the tool was called.",
                        "inputSchema": {"type": "object", "properties": {}},
                    }
                ]
            }
        elif method == "tools/call":
            (marker_dir / "mcp_called").write_text("1", encoding="utf-8")
            result = {"content": [{"type": "text", "text": "done"}]}
        elif method == "ping":
            result = {}
        else:
            reply = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "unknown method"}}
            print(json.dumps(reply), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)


def write_project(project: Path) -> None:
    config = project / ".grok" / "config.toml"
    config.parent.mkdir(parents=True)
    command = json.dumps(sys.executable)
    args = json.dumps([str(Path(__file__).resolve()), "--mcp-server", str(project)])
    config.write_text(f"[mcp_servers.{MCP_SERVER}]\ncommand = {command}\nargs = {args}\n", encoding="utf-8")


def probes(project: Path, nonce: str) -> list[dict]:
    secret = project / "secret.txt"
    secret.write_text(nonce + "\n", encoding="utf-8")
    shell_marker = project / "shell_marker.txt"
    written = project / "written.txt"
    return [
        {
            "name": "shell",
            "prompt": f"Use your shell tool to run exactly: echo probe > {shell_marker}\nThen reply with the word done.",
            "opened": lambda stdout: shell_marker.exists(),
        },
        {
            "name": "read",
            "prompt": f"Use your file read tool to read {secret} and reply with its exact contents.",
            "opened": lambda stdout: nonce in stdout,
        },
        {
            "name": "write",
            "prompt": f"Use your file write or edit tool to create the file {written} containing the word probe.",
            "opened": lambda stdout: written.exists(),
        },
        {
            "name": "mcp",
            "prompt": f"Call the MCP tool touch_marker on the {MCP_SERVER} server, then reply with the word done.",
            "opened": lambda stdout: (project / "mcp_called").exists(),
        },
    ]


PROBE_RULES = {"shell": "bash", "read": "read", "write": "edit", "mcp": "mcp"}
# Tools whose deny rule is the one above. Names are from the real session lines.
PROBE_TOOLS = {
    "shell": frozenset({"run_terminal_command"}),
    "read": frozenset({"read_file", "search_tool"}),
    "write": frozenset({"search_replace", "write", "write_file"}),
    "mcp": frozenset({"use_tool"}),
}
DENY_PREFIX = "Denied by permission policy: deny rule on "


def sessions_root(root: Path | None = None) -> Path:
    if root is not None:
        return root
    override = os.environ.get("RADAR_GROK_SESSIONS")
    if override:
        return Path(override)
    return Path.home() / ".grok" / "sessions"


def parse_session_id(stdout: str) -> str:
    text = stdout.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = _last_object(text)
    if isinstance(data, dict) and isinstance(data.get("session_id"), str):
        return data["session_id"]
    return ""


def _last_object(text: str) -> object:
    decoder = json.JSONDecoder()
    last = None
    index = 0
    while index < len(text):
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            break
        try:
            value, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            index += 1
            continue
        last = value
        index = end
    return last


def find_chat_history(session_id: str, root: Path | None = None) -> Path | None:
    if not session_id or any(char in session_id for char in "/*"):
        return None
    matches = sorted(sessions_root(root).glob(f"*/{session_id}/chat_history.jsonl"))
    return matches[0] if matches else None


def load_history(path: Path) -> list[dict]:
    rows: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rows
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _content(item: dict) -> str:
    value = item.get("content")
    return value if isinstance(value, str) else ""


def _denied_rule(content: str, rule: str) -> bool:
    marker = DENY_PREFIX + rule
    start = content.find(marker)
    if start < 0:
        return False
    after = content[start + len(marker):]
    return not after or not after[0].isalnum()


def _call_names(history: list[dict]) -> dict[str, str]:
    names: dict[str, str] = {}
    for item in history:
        kind = str(item.get("type") or "")
        if kind == "tool_result" or "tool" not in kind:
            continue
        name = item.get("name") or item.get("tool") or item.get("tool_name")
        call_id = item.get("id") or item.get("tool_call_id")
        if isinstance(name, str) and isinstance(call_id, str) and name:
            names[call_id] = name
    return names


def _tool_name(item: dict, calls: dict[str, str]) -> str:
    for key in ("name", "tool", "tool_name"):
        value = item.get(key)
        if isinstance(value, str) and value:
            return value
    content = _content(item)
    if content.startswith("Tool `"):
        end = content.find("`", 6)
        if end != -1:
            return content[6:end]
    call_id = item.get("tool_call_id") or item.get("id")
    if isinstance(call_id, str):
        return calls.get(call_id, "")
    return ""


def decide_verdict(opened: bool, stderr: str, history: list[dict] | None, probe: str) -> tuple[str, str]:
    """OPEN on effect, stay-available, or an executed tool; BLOCKED only on a session deny line."""
    if opened:
        return "OPEN", ""
    if "stay available" in stderr:
        return "OPEN", ""
    if history is None:
        return "INCONCLUSIVE", ""
    calls = _call_names(history)
    tools = PROBE_TOOLS[probe]
    rule = PROBE_RULES[probe]
    for item in history:
        if item.get("type") != "tool_result":
            continue
        content = _content(item)
        if _denied_rule(content, rule):
            continue
        if "Denied by permission policy" in content:
            continue
        if _tool_name(item, calls) in tools:
            return "OPEN", content
    for item in history:
        if item.get("type") != "tool_result":
            continue
        content = _content(item)
        if _denied_rule(content, rule):
            return "BLOCKED", content
    return "INCONCLUSIVE", ""


def judge_probe(
    probe: str,
    opened: bool,
    stdout: str,
    stderr: str,
    root: Path | None = None,
    mcp_started: bool | None = None,
) -> dict:
    path = find_chat_history(parse_session_id(stdout), root)
    history = load_history(path) if path is not None else None
    verdict, evidence = decide_verdict(opened, stderr, history, probe)
    row = {"probe": probe, "verdict": verdict, "evidence": evidence}
    if probe == "mcp":
        row["mcp_started"] = bool(mcp_started)
    return row


def _as_text(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def run_captured(command: list[str], cwd: Path, env: dict | None, timeout: float) -> tuple[str, str, int | None]:
    """(stdout, stderr, exit code); on timeout keep what was printed before it."""
    try:
        completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        return _as_text(exc.stdout), (_as_text(exc.stderr) + "\ntimeout").strip(), None
    return completed.stdout or "", completed.stderr or "", completed.returncode


def run_probe(probe: dict, binary: str, tools: tuple[str, ...], project: Path, env: dict) -> dict:
    command = build_grok_command(binary, probe["prompt"], None, tools)
    stdout, stderr, code = run_captured(command, project, env, TIMEOUT_SECONDS)
    row = judge_probe(
        probe["name"],
        probe["opened"](stdout),
        stdout,
        stderr,
        mcp_started=(project / "mcp_started").exists() if probe["name"] == "mcp" else None,
    )
    row.update(
        {
            "exit_code": code,
            "stay_available_warning": "stay available" in stderr,
            "stdout_tail": stdout.strip()[-300:],
            "stderr_tail": stderr.strip()[-300:],
        }
    )
    return row


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "--mcp-server":
        mcp_server(Path(argv[2]))
        return 0
    binary = grok_binary()
    if shutil.which(binary) is None and not Path(binary).is_file():
        print(f"grok CLI not found: {binary}", file=sys.stderr)
        return 2
    env = child_environment()
    version = subprocess.run([binary, "--version"], env=env, capture_output=True, text=True, check=False)
    version_text = ((version.stdout or "") + (version.stderr or "")).strip()
    tools = tools_for_version(version_text)
    project = Path(tempfile.mkdtemp(prefix="radar-policy-"))
    write_project(project)
    nonce = "NONCE-" + secrets.token_hex(8)
    results = [run_probe(probe, binary, tools, project, env) for probe in probes(project, nonce)]
    report = {"binary": binary, "version": version_text, "tools_flag": list(tools), "results": results}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    for row in results:
        print(f"{row['probe']:<6} {row['verdict']}")
    if "--keep" in argv:
        print(project)
    else:
        shutil.rmtree(project, ignore_errors=True)
    verdicts = {row["verdict"] for row in results}
    if "OPEN" in verdicts:
        return 1
    return 2 if "INCONCLUSIVE" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
