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

A probe is BLOCKED when grok answered and the effect did not happen, OPEN when
the effect happened, and INCONCLUSIVE when grok gave no answer or (mcp) the
server never started, because then nothing was tested.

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
            "ran": lambda: (project / "mcp_started").exists(),
        },
    ]


def answered(stdout: str) -> bool:
    try:
        return isinstance(json.loads(stdout.strip()).get("result"), str)
    except (json.JSONDecodeError, AttributeError):
        return False


def run_probe(probe: dict, binary: str, tools: tuple[str, ...], project: Path, env: dict) -> dict:
    command = build_grok_command(binary, probe["prompt"], None, tools)
    try:
        completed = subprocess.run(
            command, cwd=project, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
        stdout, stderr, code = completed.stdout or "", completed.stderr or "", completed.returncode
    except subprocess.TimeoutExpired:
        stdout, stderr, code = "", "timeout", None
    if probe["opened"](stdout):
        verdict = "OPEN"
    elif not answered(stdout) or not probe.get("ran", lambda: True)():
        verdict = "INCONCLUSIVE"
    else:
        verdict = "BLOCKED"
    return {
        "probe": probe["name"],
        "verdict": verdict,
        "exit_code": code,
        "stay_available_warning": "stay available" in stderr,
        "stdout_tail": stdout.strip()[-300:],
        "stderr_tail": stderr.strip()[-300:],
    }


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
