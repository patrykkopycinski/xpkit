"""
xpkit/doctor.py — System readiness checker for all harnesses.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from xpkit.transpile import C


def _run(cmd: list[str]) -> tuple[bool, str]:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return result.returncode == 0, (result.stdout + result.stderr).strip()
    except FileNotFoundError:
        return False, "command not found"
    except subprocess.TimeoutExpired:
        return False, "timed out"


def _which(name: str) -> str | None:
    for path_dir in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(path_dir) / name
        if candidate.exists():
            return str(candidate)
    return None


def check_cursor() -> list[dict[str, Any]]:
    results = []

    ok, version = _run(["cursor", "--version"])
    results.append({
        "check": "cursor CLI",
        "ok": ok,
        "message": version[:50] if ok else "Cursor CLI not found. Install from https://cursor.com",
    })

    ok2, _ = _run(["cursor", "--help"])
    results.append({
        "check": "cursor CLI functional",
        "ok": ok2,
        "message": "Cursor CLI responds" if ok2 else "Cursor CLI not responding",
    })

    return results


def check_claude() -> list[dict[str, Any]]:
    results = []

    ok, version = _run(["claude", "--version"])
    results.append({
        "check": "claude CLI",
        "ok": ok,
        "message": version[:50] if ok else "Claude Code CLI not found. Install: npm install -g @anthropic-ai/claude-code",
    })

    claude_skills = Path.home() / ".claude" / "skills"
    results.append({
        "check": "Claude skills directory",
        "ok": claude_skills.exists(),
        "message": str(claude_skills) if claude_skills.exists() else f"mkdir -p {claude_skills}",
    })

    return results


def check_hermes() -> list[dict[str, Any]]:
    results = []

    hermes_home = Path.home() / ".hermes"
    hermes_skills = hermes_home / "skills"
    results.append({
        "check": "Hermes home",
        "ok": hermes_home.exists(),
        "message": str(hermes_home) if hermes_home.exists() else f"Hermes not initialized. Hermes home expected at {hermes_home}",
    })
    results.append({
        "check": "Hermes skills directory",
        "ok": hermes_skills.exists(),
        "message": str(hermes_skills) if hermes_skills.exists() else f"mkdir -p {hermes_skills}",
    })

    # Check if hermes-agent CLI exists
    hermes_bin = _which("hermes-agent")
    results.append({
        "check": "hermes-agent CLI",
        "ok": hermes_bin is not None,
        "message": hermes_bin if hermes_bin else "hermes-agent CLI not in PATH",
    })

    return results


def check_pi() -> list[dict[str, Any]]:
    results = []

    pi_bin = _which("pi")
    results.append({
        "check": "pi CLI",
        "ok": pi_bin is not None,
        "message": pi_bin if pi_bin else "pi CLI not in PATH. Install from @earendil-works/pi-coding-agent",
    })

    node_bin = _which("node")
    results.append({
        "check": "node.js",
        "ok": node_bin is not None,
        "message": node_bin if node_bin else "node.js not found. Required for pi extensions and MCP servers",
    })

    if node_bin:
        ok, version = _run(["node", "--version"])
        results.append({
            "check": "node.js version",
            "ok": ok,
            "message": version if ok else "node --version failed",
        })

    return results


def check_xpkit() -> list[dict[str, Any]]:
    results = []

    ok, out = _run(["python3", "-m", "xpkit", "--help"])
    results.append({
        "check": "xpkit CLI",
        "ok": ok,
        "message": "xpkit installed" if ok else "xpkit not installed. Run: pip install -e \".[dev]\"",
    })

    yaml_ok = True
    try:
        import yaml
    except ImportError:
        yaml_ok = False
    results.append({
        "check": "PyYAML",
        "ok": yaml_ok,
        "message": "PyYAML installed" if yaml_ok else "pip install pyyaml",
    })

    litellm_ok = True
    try:
        import litellm
    except ImportError:
        litellm_ok = False
    results.append({
        "check": "LiteLLM (optional, for evals)",
        "ok": litellm_ok,
        "message": "LiteLLM installed" if litellm_ok else "pip install litellm (enables evals with any model provider)",
    })

    has_api_key = bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("LITELLM_API_KEY"))
    results.append({
        "check": "LLM API key (for evals)",
        "ok": has_api_key,
        "message": "API key found" if has_api_key else "Set OPENAI_API_KEY or LITELLM_API_KEY for semantic evals",
    })

    return results


def run_doctor() -> dict[str, list[dict[str, Any]]]:
    return {
        "xpkit": check_xpkit(),
        "cursor": check_cursor(),
        "claude": check_claude(),
        "hermes": check_hermes(),
        "pi": check_pi(),
    }


def print_report(report: dict[str, list[dict[str, Any]]]) -> int:
    print(C.bold("xpkit Doctor — System Readiness Report"))
    print()

    total_pass = 0
    total_fail = 0

    for section, checks in report.items():
        print(f"{C.bold(section.upper())}")
        for c in checks:
            icon = "✅" if c["ok"] else "❌"
            print(f"  {icon} {c['check']}: {c['message']}")
            if c["ok"]:
                total_pass += 1
            else:
                total_fail += 1
        print()

    print(f"{C.bold('Summary')}: {total_pass} passed, {total_fail} failed")
    if total_fail > 0:
        print(f"\n{C.warn('Some harnesses are not fully configured. Fix the issues above to use all features.')}")

    return 0 if total_fail == 0 else 1
