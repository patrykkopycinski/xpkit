#!/usr/bin/env python3
"""
xpkit v2 — Cross-Platform Plugin Transpiler

Reads a unified xp-plugin.yaml manifest and generates native artifacts for:
  - Cursor        (.cursor/rules, .cursor/commands, .cursor/hooks.json, .cursor/mcp.json,
                   .cursor/skills/, .cursor/agents/, .cursor/lsp.json)
  - Claude Code   (.claude-plugin/, skills/, commands/, agents/, hooks/, output-styles/,
                   .mcp.json, .lsp.json, monitors/, themes/)
  - Hermes        (~/.hermes/skills/)
  - pi            (src/extensions/*.mjs, skills/, .mcp.json adapter config)

Usage:
  xpkit transpile [manifest] [-o out/] [-v] [--dry-run]
  xpkit watch     [manifest] [-o out/] [-v]
  xpkit init      [name] [-o path]
  xpkit validate  [manifest]
  xpkit clean     [-o out/]
  xpkit diff      [manifest] [-o out/] [-v]
  xpkit import    [dir] [-o manifest.yaml]
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from textwrap import dedent, indent
from typing import Any

import yaml


class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    @classmethod
    def ok(cls, text: str) -> str:
        return f"{cls.GREEN}✅{cls.RESET} {text}"

    @classmethod
    def err(cls, text: str) -> str:
        return f"{cls.RED}❌{cls.RESET} {text}"

    @classmethod
    def warn(cls, text: str) -> str:
        return f"{cls.YELLOW}⚠️{cls.RESET} {text}"

    @classmethod
    def info(cls, text: str) -> str:
        return f"{cls.BLUE}ℹ️{cls.RESET} {text}"

    @classmethod
    def bold(cls, text: str) -> str:
        return f"{cls.BOLD}{text}{cls.RESET}"


def vlog(verbose: bool, msg: str) -> None:
    if verbose:
        print(f"  {C.CYAN}[verbose]{C.RESET} {msg}")


def clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ── Schema Normalization ────────────────────────────────────────────────────

def _normalize_manifest(manifest: dict) -> dict:
    """Normalize legacy schemas to the current flat schema."""
    m = dict(manifest)

    # Normalize rules: legacy dict-per-harness -> flat list with harness overrides
    rules = m.get("rules", {})
    if isinstance(rules, dict):
        flat_rules = []
        for harness, rule_list in rules.items():
            if not isinstance(rule_list, list):
                continue
            for rule in rule_list:
                if rule == "pass":
                    continue
                if isinstance(rule, dict):
                    nr = dict(rule)
                    nr[harness] = True  # mark which harness this belongs to
                    flat_rules.append(nr)
        m["rules"] = flat_rules
    elif not isinstance(rules, list):
        m["rules"] = []

    # Normalize agents: legacy dict-per-harness -> flat list with harness overrides
    agents = m.get("agents", {})
    if isinstance(agents, dict):
        flat_agents = []
        for harness, agent_list in agents.items():
            if not isinstance(agent_list, list):
                continue
            for agent in agent_list:
                if isinstance(agent, dict):
                    na = dict(agent)
                    na[harness] = True
                    flat_agents.append(na)
        m["agents"] = flat_agents
    elif not isinstance(agents, list):
        m["agents"] = []

    # Normalize output_styles: legacy dict-per-harness -> flat dict
    styles = m.get("output_styles", {})
    if isinstance(styles, dict):
        m["output_styles"] = styles
    elif isinstance(styles, list):
        m["output_styles"] = {"claude": styles}

    return m


# ── Validation ──────────────────────────────────────────────────────────────

def validate_manifest(manifest: dict, source: str = "manifest") -> list[str]:
    """Validate manifest structure. Returns list of error strings."""
    errors: list[str] = []

    # Required root fields
    for field in ("name", "description"):
        if field not in manifest:
            errors.append(f"{source}: missing required field '{field}'")
        elif not isinstance(manifest[field], str):
            errors.append(f"{source}: '{field}' must be a string")

    # Optional metadata validation
    if "author" in manifest and not isinstance(manifest["author"], (dict, str)):
        errors.append(f"{source}: 'author' must be a dict or string")
    if "license" in manifest and not isinstance(manifest["license"], str):
        errors.append(f"{source}: 'license' must be a string")
    if "keywords" in manifest and not isinstance(manifest["keywords"], list):
        errors.append(f"{source}: 'keywords' must be a list")
    if "category" in manifest and not isinstance(manifest["category"], str):
        errors.append(f"{source}: 'category' must be a string")
    if "tags" in manifest and not isinstance(manifest["tags"], list):
        errors.append(f"{source}: 'tags' must be a list")

    # Skills
    skills = manifest.get("skills", [])
    if not isinstance(skills, list):
        errors.append(f"{source}: 'skills' must be a list")
    else:
        for i, skill in enumerate(skills):
            if not isinstance(skill, dict):
                errors.append(f"{source}: skill[{i}] must be a mapping")
                continue
            for f in ("name", "description", "content"):
                if f not in skill:
                    n = skill.get("name", "?")
                    errors.append(f"{source}: skill[{i}] ('{n}') missing '{f}'")

    # Rules
    rules = manifest.get("rules", [])
    if isinstance(rules, list):
        for i, rule in enumerate(rules):
            if not isinstance(rule, dict):
                errors.append(f"{source}: rules[{i}] must be a mapping")
                continue
            if "name" not in rule:
                errors.append(f"{source}: rules[{i}] missing 'name'")
            if "content" not in rule:
                errors.append(f"{source}: rules[{i}] ('{rule.get('name', '?')}') missing 'content'")

    # Commands
    commands = manifest.get("commands", [])
    if isinstance(commands, list):
        for i, cmd in enumerate(commands):
            if not isinstance(cmd, dict):
                errors.append(f"{source}: commands[{i}] must be a mapping")
                continue
            for f in ("name", "description"):
                if f not in cmd:
                    errors.append(f"{source}: commands[{i}] ('{cmd.get('name', '?')}') missing '{f}'")

    # Hooks
    hooks = manifest.get("hooks", [])
    if isinstance(hooks, list):
        for i, hook in enumerate(hooks):
            if not isinstance(hook, dict):
                errors.append(f"{source}: hooks[{i}] must be a mapping")
                continue
            if "event" not in hook:
                errors.append(f"{source}: hooks[{i}] missing 'event'")

    # Agents
    agents = manifest.get("agents", [])
    if isinstance(agents, list):
        for i, agent in enumerate(agents):
            if not isinstance(agent, dict):
                errors.append(f"{source}: agents[{i}] must be a mapping")
                continue
            for f in ("name", "description"):
                if f not in agent:
                    errors.append(f"{source}: agents[{i}] ('{agent.get('name', '?')}') missing '{f}'")

    # Output styles
    styles = manifest.get("output_styles", {})
    if isinstance(styles, dict):
        for harness, style_list in styles.items():
            if not isinstance(style_list, list):
                errors.append(f"{source}: output_styles.{harness} must be a list")
                continue
            for i, style in enumerate(style_list):
                if not isinstance(style, dict):
                    errors.append(f"{source}: output_styles.{harness}[{i}] must be a mapping")
                    continue
                for f in ("name", "content"):
                    if f not in style:
                        errors.append(f"{source}: output_styles.{harness}[{i}] ('{style.get('name', '?')}') missing '{f}'")

    # LSP servers
    lsp = manifest.get("lsp_servers", [])
    if isinstance(lsp, list):
        for i, server in enumerate(lsp):
            if not isinstance(server, dict):
                errors.append(f"{source}: lsp_servers[{i}] must be a mapping")
                continue
            for f in ("name", "command"):
                if f not in server:
                    errors.append(f"{source}: lsp_servers[{i}] missing '{f}'")

    # Monitors
    monitors = manifest.get("monitors", [])
    if isinstance(monitors, list):
        for i, mon in enumerate(monitors):
            if not isinstance(mon, dict):
                errors.append(f"{source}: monitors[{i}] must be a mapping")
                continue
            for f in ("name", "command"):
                if f not in mon:
                    errors.append(f"{source}: monitors[{i}] missing '{f}'")

    # Themes
    themes = manifest.get("themes", [])
    if isinstance(themes, list):
        for i, theme in enumerate(themes):
            if not isinstance(theme, dict):
                errors.append(f"{source}: themes[{i}] must be a mapping")
                continue
            for f in ("name", "base"):
                if f not in theme:
                    errors.append(f"{source}: themes[{i}] missing '{f}'")

    return errors


# ── Generators ──────────────────────────────────────────────────────────────

def generate_skills(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    """Skills are portable; copy into every harness with harness-specific frontmatter."""
    skills = manifest.get("skills", [])
    for skill in skills:
        name = skill["name"]
        description = skill["description"]
        content = skill.get("content", "")
        base_front = {"name": name, "description": description}

        # Hermes
        hermes_meta = skill.get("hermes", {})
        cat = hermes_meta.get("category", "general") if isinstance(hermes_meta, dict) else "general"
        h_front = dict(base_front)
        if isinstance(hermes_meta, dict) and hermes_meta and hermes_meta != "pass":
            h_front.update(hermes_meta)
        skill_text = f"---\n{yaml.dump(h_front, sort_keys=False)}---\n\n{content}\n"
        write_text(out_dir / "hermes" / "skills" / cat / name / "SKILL.md", skill_text)
        vlog(verbose, f"skill → hermes/{cat}/{name}")

        # Cursor
        c_meta = skill.get("cursor", {})
        c_front = dict(base_front)
        if isinstance(c_meta, dict) and c_meta and c_meta != "pass":
            c_front.update(c_meta)
        skill_text = f"---\n{yaml.dump(c_front, sort_keys=False)}---\n\n{content}\n"
        write_text(out_dir / "cursor" / "skills" / name / "SKILL.md", skill_text)
        vlog(verbose, f"skill → cursor/{name}")

        # Claude
        cl_meta = skill.get("claude", {})
        cl_front = dict(base_front)
        if isinstance(cl_meta, dict) and cl_meta and cl_meta != "pass":
            cl_front.update(cl_meta)
        skill_text = f"---\n{yaml.dump(cl_front, sort_keys=False)}---\n\n{content}\n"
        write_text(out_dir / "claude" / "skills" / name / "SKILL.md", skill_text)
        vlog(verbose, f"skill → claude/{name}")

        # pi
        pi_meta = skill.get("pi", {})
        pi_front = dict(base_front)
        if isinstance(pi_meta, dict) and pi_meta and pi_meta != "pass":
            pi_front.update(pi_meta)
        skill_text = f"---\n{yaml.dump(pi_front, sort_keys=False)}---\n\n{content}\n"
        write_text(out_dir / "pi" / "skills" / name / "SKILL.md", skill_text)
        vlog(verbose, f"skill → pi/{name}")


def generate_cursor_rules(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    rules = manifest.get("rules", [])
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        name = rule["name"]
        description = rule.get("description", name)
        globs = rule.get("globs", ["*"])
        content = rule.get("content", "")
        text = f"---\ndescription: {description}\nglobs: {globs}\n---\n\n{content}\n"
        write_text(out_dir / "cursor" / "rules" / f"{name}.mdc", text)
        vlog(verbose, f"rule → cursor/{name}.mdc")


def generate_claude_output_styles(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    """Generate Claude output-styles from explicit + rule-derived styles."""
    styles_dir = out_dir / "claude" / "output-styles"
    styles_by_file: dict[str, dict] = {}

    # From rules
    for rule in manifest.get("rules", []):
        if not isinstance(rule, dict):
            continue
        name = rule.get("name", "")
        if not name:
            continue
        fname = name.lower().replace(" ", "-") + ".md"
        if fname not in styles_by_file:
            styles_by_file[fname] = {
                "name": name,
                "description": rule.get("description", f"Style from {name} rule"),
                "keep_coding_instructions": False,
                "content": rule.get("content", ""),
            }

    # From explicit output_styles.claude
    for style in manifest.get("output_styles", {}).get("claude", []):
        if not isinstance(style, dict):
            continue
        fname = style["name"].lower().replace(" ", "-") + ".md"
        styles_by_file[fname] = {
            "name": style["name"],
            "description": style.get("description", style["name"]),
            "keep_coding_instructions": style.get("keep_coding_instructions", False),
            "force_for_plugin": style.get("force_for_plugin", False),
            "content": style.get("content", ""),
        }

    for fname, style in styles_by_file.items():
        front = {
            "name": style["name"],
            "description": style["description"],
        }
        if style.get("keep_coding_instructions"):
            front["keep-coding-instructions"] = True
        if style.get("force_for_plugin"):
            front["force-for-plugin"] = True
        text = f"---\n{yaml.dump(front, sort_keys=False)}---\n\n{style['content']}\n"
        write_text(styles_dir / fname, text)
        vlog(verbose, f"output-style → claude/output-styles/{fname}")


def generate_cursor_commands(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    commands = manifest.get("commands", [])
    for cmd in commands:
        if not isinstance(cmd, dict):
            continue
        name = cmd["name"]
        description = cmd.get("description", "")
        prompt = cmd.get("prompt", "")
        cursor_meta = cmd.get("cursor", {})
        front = {"name": name}
        if isinstance(cursor_meta, dict) and cursor_meta:
            if "id" in cursor_meta:
                front["id"] = cursor_meta["id"]
            if "category" in cursor_meta:
                front["category"] = cursor_meta["category"]
        if front:
            header = f"---\n{yaml.dump(front, sort_keys=False)}---\n\n"
        else:
            header = f"# {name}\n\n"
        text = f"{header}{description}\n\n{prompt}\n"
        write_text(out_dir / "cursor" / "commands" / f"{name.lstrip('/').replace('/', '-')}.md", text)
        vlog(verbose, f"command → cursor/{name}.md")


def generate_claude_commands(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    commands = manifest.get("commands", [])
    for cmd in commands:
        if not isinstance(cmd, dict):
            continue
        name = cmd["name"]
        description = cmd.get("description", "")
        prompt = cmd.get("prompt", "")
        claude_meta = cmd.get("claude", {})
        front = {"name": name}
        if isinstance(claude_meta, dict) and claude_meta:
            if "id" in claude_meta:
                front["id"] = claude_meta["id"]
            if "category" in claude_meta:
                front["category"] = claude_meta["category"]
        if front:
            header = f"---\n{yaml.dump(front, sort_keys=False)}---\n\n"
        else:
            header = f"# {name}\n\n"
        text = f"{header}{description}\n\n{prompt}\n"
        write_text(out_dir / "claude" / "commands" / f"{name.lstrip('/').replace('/', '-')}.md", text)
        vlog(verbose, f"command → claude/{name}.md")


def generate_claude_agents(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    agents = manifest.get("agents", [])
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        name = agent["name"]
        front = {
            "name": name,
            "description": agent.get("description", ""),
            "model": agent.get("model", "sonnet"),
            "effort": agent.get("effort", "medium"),
            "maxTurns": agent.get("maxTurns", 20),
        }
        for key in ("tools", "disallowedTools", "skills", "memory", "background", "isolation"):
            if key in agent:
                front[key] = agent[key]
        content = agent.get("content", agent.get("system_prompt", ""))
        text = f"---\n{yaml.dump(front, sort_keys=False)}---\n\n{content}\n"
        write_text(out_dir / "claude" / "agents" / f"{name}.md", text)
        vlog(verbose, f"agent → claude/{name}.md")


def generate_cursor_agents(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    agents = manifest.get("agents", [])
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        name = agent["name"]
        content = agent.get("content", agent.get("system_prompt", ""))
        text = f"# {name}\n\n{agent.get('description', '')}\n\n{content}\n"
        write_text(out_dir / "cursor" / "agents" / f"{name}.md", text)
        vlog(verbose, f"agent → cursor/{name}.md")


def generate_cursor_hooks(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    hooks = manifest.get("hooks", [])
    if not hooks:
        return
    result = {"version": 1, "hooks": {}}
    for hook in hooks:
        if not isinstance(hook, dict):
            continue
        event = hook.get("event", "")
        cursor_hook = hook.get("cursor", {})
        if not isinstance(cursor_hook, dict) or not cursor_hook:
            # Try legacy format
            if "command" in hook and "matcher" in hook:
                cursor_hook = {"command": hook["command"], "matcher": hook["matcher"]}
            else:
                continue
        if event not in result["hooks"]:
            result["hooks"][event] = []
        result["hooks"][event].append(cursor_hook)
    write_text(out_dir / "cursor" / "hooks.json", json.dumps(result, indent=2))
    vlog(verbose, "hooks → cursor/hooks.json")


def generate_claude_hooks(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    hooks = manifest.get("hooks", [])
    if not hooks:
        return
    result: dict[str, list] = {}
    for hook in hooks:
        if not isinstance(hook, dict):
            continue
        event = hook.get("event", "")
        claude_hook = hook.get("claude", {})
        if not isinstance(claude_hook, dict) or not claude_hook:
            # Try legacy format
            if "type" in hook and "command" in hook:
                claude_hook = {"type": hook["type"], "command": hook["command"], "matcher": hook.get("matcher", "")}
            else:
                continue
        if event not in result:
            result[event] = []
        result[event].append(claude_hook)
    write_text(out_dir / "claude" / "hooks" / "hooks.json", json.dumps({"hooks": result}, indent=2))
    vlog(verbose, "hooks → claude/hooks/hooks.json")


def _resolve_env(value: Any) -> Any:
    """Replace {{env.VAR}} with ${VAR} for shell interpolation."""
    if isinstance(value, str) and value.startswith("{{env.") and value.endswith("}}"):
        var = value[6:-2]
        return f"${{{var}}}"
    return value


def _build_mcp_config(mcp_servers: list[dict]) -> dict:
    cfg: dict[str, Any] = {"mcpServers": {}}
    for srv in mcp_servers:
        name = srv["name"]
        entry: dict[str, Any] = {"command": srv["command"]}
        if "args" in srv:
            entry["args"] = srv["args"]
        if "env" in srv:
            entry["env"] = {k: _resolve_env(v) for k, v in srv["env"].items()}
        if "cwd" in srv:
            entry["cwd"] = srv["cwd"]
        cfg["mcpServers"][name] = entry
    return cfg


def generate_cursor_mcp(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    servers = manifest.get("mcp_servers", [])
    if not servers:
        return
    cfg = _build_mcp_config(servers)
    write_text(out_dir / "cursor" / "mcp.json", json.dumps(cfg, indent=2))
    vlog(verbose, "mcp → cursor/mcp.json")


def generate_claude_mcp(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    servers = manifest.get("mcp_servers", [])
    if not servers:
        return
    cfg = _build_mcp_config(servers)
    write_text(out_dir / "claude" / ".mcp.json", json.dumps(cfg, indent=2))
    vlog(verbose, "mcp → claude/.mcp.json")


def generate_pi_mcp(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    servers = manifest.get("mcp_servers", [])
    if not servers:
        return
    cfg = _build_mcp_config(servers)
    write_text(out_dir / "pi" / "mcp.json", json.dumps(cfg, indent=2))
    vlog(verbose, "mcp → pi/mcp.json")


def generate_hermes_mcp_install(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    servers = manifest.get("mcp_servers", [])
    if not servers:
        return
    lines = ["#!/usr/bin/env bash", "set -euo pipefail", ""]
    for srv in servers:
        name = srv["name"]
        cmd = srv["command"]
        args = " ".join(srv.get("args", []))
        envs = " ".join(f"{k}={_resolve_env(v)}" for k, v in srv.get("env", {}).items())
        lines.append(f"# MCP server: {name}")
        lines.append(f"{envs} {cmd} {args} &")
        lines.append("")
    lines.append("wait")
    write_text(out_dir / "hermes" / "install-mcp.sh", "\n".join(lines) + "\n")
    vlog(verbose, "mcp-install → hermes/install-mcp.sh")


def generate_lsp_servers(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    servers = manifest.get("lsp_servers", [])
    if not servers:
        return
    cfg = {}
    for srv in servers:
        name = srv["name"]
        entry = {"command": srv["command"]}
        if "args" in srv:
            entry["args"] = srv["args"]
        if "extensionToLanguage" in srv:
            entry["extensionToLanguage"] = srv["extensionToLanguage"]
        if "env" in srv:
            entry["env"] = {k: _resolve_env(v) for k, v in srv["env"].items()}
        cfg[name] = entry
    # Cursor
    write_text(out_dir / "cursor" / "lsp.json", json.dumps(cfg, indent=2))
    vlog(verbose, "lsp → cursor/lsp.json")
    # Claude
    write_text(out_dir / "claude" / ".lsp.json", json.dumps(cfg, indent=2))
    vlog(verbose, "lsp → claude/.lsp.json")


def generate_monitors(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    monitors = manifest.get("monitors", [])
    if not monitors:
        return
    result = []
    for mon in monitors:
        entry = {
            "name": mon["name"],
            "command": mon["command"],
            "description": mon.get("description", ""),
        }
        if "when" in mon:
            entry["when"] = mon["when"]
        result.append(entry)
    write_text(out_dir / "claude" / "monitors" / "monitors.json", json.dumps(result, indent=2))
    vlog(verbose, "monitors → claude/monitors/monitors.json")


def generate_themes(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    themes = manifest.get("themes", [])
    if not themes:
        return
    for theme in themes:
        entry = {
            "name": theme["name"],
            "base": theme["base"],
        }
        if "overrides" in theme:
            entry["overrides"] = theme["overrides"]
        fname = theme["name"].lower().replace(" ", "-") + ".json"
        write_text(out_dir / "claude" / "themes" / fname, json.dumps(entry, indent=2))
        vlog(verbose, f"theme → claude/themes/{fname}")


def generate_settings(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    settings = manifest.get("settings", {})
    if not settings:
        return
    write_text(out_dir / "claude" / "settings.json", json.dumps(settings, indent=2))
    vlog(verbose, "settings → claude/settings.json")


def generate_bin(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    bins = manifest.get("bin", [])
    if not bins:
        return
    for b in bins:
        name = b["name"]
        content = b.get("content", "")
        path = out_dir / "claude" / "bin" / name
        write_text(path, content)
        if b.get("executable", False):
            path.chmod(0o755)
        vlog(verbose, f"bin → claude/bin/{name}")
    # Also add to cursor
    for b in bins:
        name = b["name"]
        content = b.get("content", "")
        path = out_dir / "cursor" / "bin" / name
        write_text(path, content)
        if b.get("executable", False):
            path.chmod(0o755)
        vlog(verbose, f"bin → cursor/bin/{name}")


def generate_pi_extensions(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    """Generate pi .mjs extensions from the unified manifest."""
    pi = manifest.get("pi", {})
    extensions = pi.get("extensions", [])
    if not extensions:
        return

    for ext in extensions:
        name = ext["name"]
        ext_dir = out_dir / "pi" / "src" / "extensions"
        # Sanitize JS function name (no hyphens)
        js_name = name.replace("-", "_").replace(" ", "_")

        # Build commands .mjs
        commands = ext.get("commands", [])
        if commands:
            lines = [
                "// Auto-generated by xpkit — do not hand-edit",
                f"export default function {js_name}_commands(pi) {{",
            ]
            for cmd in commands:
                cname = cmd["name"]
                desc = cmd.get("description", "")
                handler = dedent(cmd.get("handler", "")).strip()
                lines.append(f'    pi.registerCommand("{cname}", {{')
                lines.append(f'        description: "{desc}",')
                lines.append("        handler: async (args, ctx) => {")
                for line in handler.splitlines():
                    lines.append(f"            {line}")
                lines.append("        },")
                lines.append("    });")
            lines.append("}")
            text = "\n".join(lines) + "\n"
            write_text(ext_dir / f"xp-commands.mjs", text)
            vlog(verbose, f"pi commands → pi/src/extensions/xp-commands.mjs")

        # Build hooks .mjs
        hooks = ext.get("hooks", [])
        if hooks:
            lines = [
                "// Auto-generated by xpkit — do not hand-edit",
                f"export default function {js_name}_hooks(pi) {{",
            ]
            for hook in hooks:
                event = hook["event"]
                handler = dedent(hook.get("handler", "")).strip()
                lines.append(f'    pi.on("{event}", async (event, ctx) => {{')
                for line in handler.splitlines():
                    lines.append(f"        {line}")
                lines.append("    });")
            lines.append("}")
            text = "\n".join(lines) + "\n"
            write_text(ext_dir / f"xp-hooks.mjs", text)
            vlog(verbose, f"pi hooks → pi/src/extensions/xp-hooks.mjs")


def generate_cursor_plugin_json(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    data = {
        "name": manifest["name"],
        "displayName": manifest.get("displayName", manifest["name"]),
        "version": manifest.get("version", "0.1.0"),
        "description": manifest["description"],
    }
    for key in ("license", "keywords", "category", "tags"):
        if key in manifest:
            data[key] = manifest[key]
    if "author" in manifest:
        data["author"] = manifest["author"]
    if manifest.get("skills"):
        data["skills"] = "./skills/"
    if manifest.get("agents"):
        data["agents"] = "./agents/"
    if manifest.get("rules"):
        data["rules"] = "./rules/"
    if manifest.get("commands"):
        data["commands"] = "./commands/"
    if manifest.get("mcp_servers"):
        data["mcp"] = "mcp.json"
    if manifest.get("lsp_servers"):
        data["lspServers"] = "./lsp.json"
    if manifest.get("settings"):
        data["settings"] = "./settings.json"

    write_text(out_dir / "cursor" / ".cursor-plugin" / "plugin.json", json.dumps(data, indent=2))
    vlog(verbose, "manifest → cursor/.cursor-plugin/plugin.json")


def generate_claude_plugin_json(manifest: dict, out_dir: Path, verbose: bool = False) -> None:
    data = {
        "name": manifest["name"],
        "displayName": manifest.get("displayName", manifest["name"]),
        "version": manifest.get("version", "0.1.0"),
        "description": manifest["description"],
    }
    for key in ("license", "keywords", "category", "tags", "defaultEnabled"):
        if key in manifest:
            data[key] = manifest[key]
    if "author" in manifest:
        data["author"] = manifest["author"]
    if "homepage" in manifest:
        data["homepage"] = manifest["homepage"]
    if "repository" in manifest:
        data["repository"] = manifest["repository"]
    if "dependencies" in manifest:
        data["dependencies"] = manifest["dependencies"]
    if "userConfig" in manifest:
        data["userConfig"] = manifest["userConfig"]

    if manifest.get("skills"):
        data["skills"] = "./skills/"
    if manifest.get("commands"):
        data["commands"] = "./commands/"
    if manifest.get("agents"):
        data["agents"] = "./agents/"
    if manifest.get("hooks"):
        data["hooks"] = "./hooks/hooks.json"
    if manifest.get("mcp_servers"):
        data["mcpServers"] = "./.mcp.json"
    if manifest.get("lsp_servers"):
        data["lspServers"] = "./.lsp.json"
    if manifest.get("output_styles", {}).get("claude"):
        data["outputStyles"] = "./output-styles/"
    if manifest.get("monitors"):
        data.setdefault("experimental", {})["monitors"] = "./monitors/monitors.json"
    if manifest.get("themes"):
        data.setdefault("experimental", {})["themes"] = "./themes/"
    if manifest.get("settings"):
        data["settings"] = "./settings.json"

    write_text(out_dir / "claude" / ".claude-plugin" / "plugin.json", json.dumps(data, indent=2))
    vlog(verbose, "manifest → claude/.claude-plugin/plugin.json")


def _generate_install_script(harness: str, out_dir: Path) -> None:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        'DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
        "",
    ]
    if harness == "cursor":
        lines.extend([
            '# Copy to .cursor/',
            'DEST="${PWD}/.cursor"',
            'mkdir -p "${DEST}"',
            'cp -R "${DIR}"/rules "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/commands "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/skills "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/agents "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/hooks.json "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/mcp.json "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/lsp.json "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/settings.json "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/bin "${DEST}"/ 2>/dev/null || true',
            'mkdir -p "${DEST}"/.cursor-plugin',
            'cp "${DIR}"/.cursor-plugin/plugin.json "${DEST}"/.cursor-plugin/',
            'echo "✅ Cursor plugin installed to ${DEST}"',
        ])
    elif harness == "claude":
        lines.extend([
            '# Copy to ~/.claude/skills/<name>/',
            'PLUGIN_NAME=$(jq -r .name "${DIR}"/.claude-plugin/plugin.json)',
            'DEST="${HOME}/.claude/skills/${PLUGIN_NAME}"',
            'mkdir -p "${DEST}"',
            'cp -R "${DIR}"/.claude-plugin "${DEST}"/',
            'cp -R "${DIR}"/skills "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/commands "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/agents "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/hooks "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/output-styles "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/monitors "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/themes "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/.mcp.json "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/.lsp.json "${DEST}"/ 2>/dev/null || true',
            'cp "${DIR}"/settings.json "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/bin "${DEST}"/ 2>/dev/null || true',
            'echo "✅ Claude Code plugin installed to ${DEST}"',
            'echo "   Restart Claude Code or run: claude plugin reload"',
        ])
    elif harness == "hermes":
        lines.extend([
            '# Copy skills to ~/.hermes/skills/',
            'PLUGIN_NAME=$(basename "${DIR}")',
            'DEST="${HOME}/.hermes/skills"',
            'mkdir -p "${DEST}"',
            'cp -R "${DIR}"/skills/* "${DEST}"/ 2>/dev/null || true',
            'echo "✅ Hermes skills installed to ${DEST}"',
        ])
    elif harness == "pi":
        lines.extend([
            '# Copy to pi project',
            'DEST="${PWD}/src/extensions"',
            'mkdir -p "${DEST}"',
            'cp "${DIR}"/src/extensions/*.mjs "${DEST}"/ 2>/dev/null || true',
            'cp -R "${DIR}"/skills "${PWD}"/ 2>/dev/null || true',
            'cp "${DIR}"/mcp.json "${PWD}"/ 2>/dev/null || true',
            'echo "✅ pi extensions installed to ${DEST}"',
            'echo "   Add extensions to your launch.mjs extensionPaths array"',
        ])
    lines.append("")
    path = out_dir / harness / "install.sh"
    write_text(path, "\n".join(lines))
    path.chmod(0o755)


def generate_install_scripts(out_dir: Path) -> None:
    for harness in ("cursor", "claude", "hermes", "pi"):
        _generate_install_script(harness, out_dir)


def generate_readme(manifest: dict, out_dir: Path) -> None:
    name = manifest["name"]
    desc = manifest["description"]
    version = manifest.get("version", "0.1.0")
    readme = f"""# {name}

{desc}

**Version:** {version}

## Generated Artifacts

This plugin was generated by [xpkit](https://github.com/patrykkopycinski/xpkit) from a single unified manifest.

| Harness | Components |
|---------|-----------|
| **Cursor** | Rules, Commands, Skills, Agents, Hooks, MCP |
| **Claude Code** | Skills, Commands, Agents, Hooks, MCP, Output Styles |
| **Hermes** | Skills |
| **pi** | Extensions (.mjs), Skills, MCP |

## Quick Start

### Cursor
```bash
cd out/cursor && ./install.sh
```

### Claude Code
```bash
cd out/claude && ./install.sh
```

### Hermes
```bash
cd out/hermes && ./install.sh
```

### pi
```bash
cd out/pi && ./install.sh
```

## License

{manifest.get("license", "MIT")}
"""
    write_text(out_dir / "README.md", readme)


# ── Brownfield Import ───────────────────────────────────────────────────────

def import_brownfield(source_dir: Path, out_path: Path) -> dict:
    """Import an existing plugin directory into an xpkit manifest."""
    manifest: dict[str, Any] = {
        "name": source_dir.name,
        "description": f"Imported from {source_dir.name}",
        "version": "0.1.0",
        "skills": [],
        "rules": [],
        "commands": [],
        "agents": [],
        "hooks": [],
        "mcp_servers": [],
        "output_styles": {},
    }

    # Try to load existing manifest
    for manifest_name in (".cursor-plugin/plugin.json", ".claude-plugin/plugin.json", "plugin.json"):
        manifest_path = source_dir / manifest_name
        if manifest_path.exists():
            try:
                with open(manifest_path) as f:
                    existing = json.load(f)
                manifest["name"] = existing.get("name", manifest["name"])
                manifest["description"] = existing.get("description", manifest["description"])
                manifest["version"] = existing.get("version", "0.1.0")
                for key in ("author", "license", "keywords", "category", "tags", "homepage", "repository"):
                    if key in existing:
                        manifest[key] = existing[key]
            except (json.JSONDecodeError, IOError):
                pass
            break

    # Import skills
    for skills_dir in (source_dir / "skills", source_dir / ".cursor/skills", source_dir / ".claude/skills"):
        if skills_dir.exists():
            for skill_path in skills_dir.rglob("SKILL.md"):
                rel = skill_path.relative_to(skills_dir)
                name = rel.parent.name if len(rel.parent.parts) > 0 else rel.stem
                try:
                    content = skill_path.read_text()
                    # Extract frontmatter
                    if content.startswith("---"):
                        _, front, body = content.split("---", 2)
                        front_data = yaml.safe_load(front)
                    else:
                        front_data = {"name": name, "description": ""}
                        body = content
                    manifest["skills"].append({
                        "name": front_data.get("name", name),
                        "description": front_data.get("description", ""),
                        "content": body.strip(),
                    })
                except Exception:
                    pass

    # Import rules
    for rules_dir in (source_dir / "rules", source_dir / ".cursor/rules"):
        if rules_dir.exists():
            for rule_path in rules_dir.glob("*.mdc"):
                try:
                    content = rule_path.read_text()
                    if content.startswith("---"):
                        _, front, body = content.split("---", 2)
                        front_data = yaml.safe_load(front)
                    else:
                        front_data = {"description": rule_path.stem}
                        body = content
                    globs = front_data.get("globs", ["*"])
                    if isinstance(globs, str):
                        globs = [globs]
                    manifest["rules"].append({
                        "name": rule_path.stem,
                        "description": front_data.get("description", rule_path.stem),
                        "globs": globs,
                        "content": body.strip(),
                    })
                except Exception:
                    pass

    # Import commands
    for cmds_dir in (source_dir / "commands", source_dir / ".cursor/commands"):
        if cmds_dir.exists():
            for cmd_path in cmds_dir.glob("*.md"):
                try:
                    content = cmd_path.read_text()
                    if content.startswith("---"):
                        _, front, body = content.split("---", 2)
                        front_data = yaml.safe_load(front)
                    else:
                        front_data = {"name": cmd_path.stem}
                        body = content
                    manifest["commands"].append({
                        "name": front_data.get("name", cmd_path.stem),
                        "description": front_data.get("description", ""),
                        "prompt": body.strip(),
                    })
                except Exception:
                    pass

    # Import agents
    for agents_dir in (source_dir / "agents", source_dir / ".cursor/agents", source_dir / ".github/agents"):
        if agents_dir.exists():
            for agent_path in agents_dir.glob("*.md"):
                try:
                    content = agent_path.read_text()
                    if content.startswith("---"):
                        _, front, body = content.split("---", 2)
                        front_data = yaml.safe_load(front)
                    else:
                        front_data = {"name": agent_path.stem}
                        body = content
                    manifest["agents"].append({
                        "name": front_data.get("name", agent_path.stem),
                        "description": front_data.get("description", ""),
                        "model": front_data.get("model", "sonnet"),
                        "effort": front_data.get("effort", "medium"),
                        "maxTurns": front_data.get("maxTurns", 20),
                        "content": body.strip(),
                    })
                except Exception:
                    pass

    # Import MCP servers
    for mcp_path in (source_dir / "mcp.json", source_dir / ".mcp.json", source_dir / ".cursor/mcp.json"):
        if mcp_path.exists():
            try:
                with open(mcp_path) as f:
                    mcp_data = json.load(f)
                for srv_name, srv_cfg in mcp_data.get("mcpServers", {}).items():
                    entry = {"name": srv_name, "command": srv_cfg.get("command", "")}
                    if "args" in srv_cfg:
                        entry["args"] = srv_cfg["args"]
                    if "env" in srv_cfg:
                        entry["env"] = srv_cfg["env"]
                    manifest["mcp_servers"].append(entry)
            except (json.JSONDecodeError, IOError):
                pass
            break

    yaml.dump(manifest, out_path.open("w"), sort_keys=False)
    return manifest


# ── Transpile Orchestrator ──────────────────────────────────────────────────

def transpile(manifest_path: Path, out_dir: Path, verbose: bool = False, dry_run: bool = False) -> bool:
    """Run the full transpile pipeline. Returns True on success."""
    print(f"{C.bold('Transpiling')} {manifest_path} → {out_dir}")

    try:
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(C.err(f"Failed to read manifest: {e}"))
        return False

    if not isinstance(manifest, dict):
        print(C.err("Manifest must be a YAML mapping"))
        return False

    # Normalize legacy schemas
    manifest = _normalize_manifest(manifest)

    # Validate
    errors = validate_manifest(manifest)
    if errors:
        print(C.err(f"Manifest validation failed ({len(errors)} error{'s' if len(errors) > 1 else ''}):"))
        for e in errors:
            print(f"  • {e}")
        return False

    if dry_run:
        print(C.info("Dry-run mode — no files written"))
        print(C.ok("Dry-run complete — manifest is valid"))
        return True

    # Clean output directories
    for harness in ("cursor", "claude", "hermes", "pi"):
        clean_dir(out_dir / harness)

    # Generate artifacts
    generate_skills(manifest, out_dir, verbose)
    generate_cursor_rules(manifest, out_dir, verbose)
    generate_claude_output_styles(manifest, out_dir, verbose)
    generate_cursor_commands(manifest, out_dir, verbose)
    generate_claude_commands(manifest, out_dir, verbose)
    generate_claude_agents(manifest, out_dir, verbose)
    generate_cursor_agents(manifest, out_dir, verbose)
    generate_cursor_hooks(manifest, out_dir, verbose)
    generate_claude_hooks(manifest, out_dir, verbose)
    generate_cursor_mcp(manifest, out_dir, verbose)
    generate_claude_mcp(manifest, out_dir, verbose)
    generate_pi_mcp(manifest, out_dir, verbose)
    generate_hermes_mcp_install(manifest, out_dir, verbose)
    generate_lsp_servers(manifest, out_dir, verbose)
    generate_monitors(manifest, out_dir, verbose)
    generate_themes(manifest, out_dir, verbose)
    generate_settings(manifest, out_dir, verbose)
    generate_bin(manifest, out_dir, verbose)
    generate_pi_extensions(manifest, out_dir, verbose)
    generate_cursor_plugin_json(manifest, out_dir, verbose)
    generate_claude_plugin_json(manifest, out_dir, verbose)
    generate_install_scripts(out_dir)
    generate_readme(manifest, out_dir)

    # Validate generated .mjs files
    mjs_files = list((out_dir / "pi").rglob("*.mjs"))
    if mjs_files:
        print(C.info("Validating generated .mjs files..."))
        for f in mjs_files:
            result = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
            if result.returncode != 0:
                print(C.err(f"Syntax error in {f}: {result.stderr.strip()}"))
                return False
            vlog(verbose, f"node --check passed: {f}")
        print(C.ok(f"All {len(mjs_files)} .mjs files pass node --check"))

    # Summary
    total = sum(1 for _ in out_dir.rglob("*") if _.is_file())
    cursor_files = sum(1 for _ in (out_dir / "cursor").rglob("*") if _.is_file())
    claude_files = sum(1 for _ in (out_dir / "claude").rglob("*") if _.is_file())
    hermes_files = sum(1 for _ in (out_dir / "hermes").rglob("*") if _.is_file())
    pi_files = sum(1 for _ in (out_dir / "pi").rglob("*") if _.is_file())
    print(C.ok(f"Transpile complete: {total} files total"))
    print(f"  Cursor:  {cursor_files} files")
    print(f"  Claude:  {claude_files} files")
    print(f"  Hermes:  {hermes_files} files")
    print(f"  pi:      {pi_files} files")

    return True


# ── Watch Mode ──────────────────────────────────────────────────────────────

def watch_mode(manifest_path: Path, out_dir: Path, verbose: bool = False) -> None:
    print(C.bold(f"Watching {manifest_path} for changes..."))
    last_mtime = 0.0
    while True:
        try:
            current_mtime = manifest_path.stat().st_mtime
            if current_mtime != last_mtime:
                last_mtime = current_mtime
                print(f"\n{C.YELLOW}[change detected]{C.RESET} {manifest_path}")
                transpile(manifest_path, out_dir, verbose)
                print("\nWaiting for changes... (Ctrl+C to stop)")
            time.sleep(1)
        except KeyboardInterrupt:
            print("\n👋 Stopped watching")
            break


# ── Diff Mode ───────────────────────────────────────────────────────────────

def diff_mode(manifest_path: Path, out_dir: Path, verbose: bool = False) -> bool:
    print(C.bold(f"Diff mode: {manifest_path} → {out_dir}"))

    if not out_dir.exists():
        print(C.warn("No existing output to diff against"))
        return transpile(manifest_path, out_dir, verbose, dry_run=False)

    # Transpile to temp dir
    with tempfile.TemporaryDirectory() as tmp:
        tmp_out = Path(tmp) / "out"
        success = transpile(manifest_path, tmp_out, verbose, dry_run=False)
        if not success:
            return False

        # Compare
        old_files = {f.relative_to(out_dir): f.read_text() for f in out_dir.rglob("*") if f.is_file()}
        new_files = {f.relative_to(tmp_out): f.read_text() for f in tmp_out.rglob("*") if f.is_file()}

        all_paths = sorted(set(old_files.keys()) | set(new_files.keys()))
        changes = []
        for p in all_paths:
            old = old_files.get(p, "")
            new = new_files.get(p, "")
            if old != new:
                if p not in old_files:
                    changes.append(("+", str(p)))
                elif p not in new_files:
                    changes.append(("-", str(p)))
                else:
                    changes.append(("~", str(p)))

        if not changes:
            print(C.ok("No changes detected"))
            return True

        print(f"\n{C.YELLOW}Changes ({len(changes)}):{C.RESET}")
        for op, p in changes:
            if op == "+":
                print(f"  {C.GREEN}+{C.RESET} {p}")
            elif op == "-":
                print(f"  {C.RED}-{C.RESET} {p}")
            else:
                print(f"  {C.YELLOW}~{C.RESET} {p}")
                if verbose:
                    old = old_files.get(Path(p), "")
                    new = new_files.get(Path(p), "")
                    diff = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", fromfile=f"a/{p}", tofile=f"b/{p}")
                    for line in diff:
                        if line.startswith("+"):
                            print(f"    {C.GREEN}{line[:80]}{C.RESET}")
                        elif line.startswith("-"):
                            print(f"    {C.RED}{line[:80]}{C.RESET}")
                        elif line.startswith("@"):
                            print(f"    {C.CYAN}{line[:80]}{C.RESET}")

    return True


# ── Init Scaffold ───────────────────────────────────────────────────────────

def init_scaffold(name: str, out_path: Path) -> None:
    manifest = {
        "name": name,
        "description": f"Plugin for {name}",
        "version": "0.1.0",
        "skills": [
            {
                "name": f"{name}-skill",
                "description": f"Core skill for {name}",
                "content": f"# {name} Skill\n\nDescribe what this skill does.\n",
            }
        ],
        "rules": [
            {
                "name": f"{name}-rules",
                "description": f"Default rules for {name}",
                "globs": ["*"],
                "content": f"# {name} Rules\n\n- Rule 1\n- Rule 2\n",
            }
        ],
        "commands": [
            {
                "name": f"/{name}-help",
                "description": f"Show help for {name}",
                "prompt": f"Explain how to use {name}.\n",
            }
        ],
        "hooks": [],
        "mcp_servers": [],
        "agents": [],
        "output_styles": {},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.dump(manifest, sort_keys=False), encoding="utf-8")
    print(C.ok(f"Created starter manifest: {out_path}"))


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(prog="xpkit", description="Cross-Platform Plugin Transpiler")
    sub = parser.add_subparsers(dest="command", required=True)

    # transpile
    p_transpile = sub.add_parser("transpile", help="Transpile manifest to all harnesses")
    p_transpile.add_argument("manifest", nargs="?", default="xp-plugin.yaml", help="Path to xp-plugin.yaml")
    p_transpile.add_argument("-o", "--out", default="out", help="Output directory")
    p_transpile.add_argument("-v", "--verbose", action="store_true")
    p_transpile.add_argument("--dry-run", action="store_true", help="Validate without writing")

    # watch
    p_watch = sub.add_parser("watch", help="Watch manifest and rebuild on change")
    p_watch.add_argument("manifest", nargs="?", default="xp-plugin.yaml")
    p_watch.add_argument("-o", "--out", default="out")
    p_watch.add_argument("-v", "--verbose", action="store_true")

    # init
    p_init = sub.add_parser("init", help="Scaffold a starter manifest")
    p_init.add_argument("name", nargs="?", default="my-plugin")
    p_init.add_argument("-o", "--out", help="Output path for manifest")
    p_init.add_argument("-t", "--template", choices=["minimal", "security", "devops", "backend"], default="minimal", help="Starter template")

    # watch-eval
    p_watch_eval = sub.add_parser("watch-eval", help="Watch manifest and re-run evals on change")
    p_watch_eval.add_argument("manifest", nargs="?", default="xp-plugin.yaml")
    p_watch_eval.add_argument("--cursor-eval", action="store_true", help="Use cursor-plugin-evals if available")
    p_watch_eval.add_argument("-i", "--interval", type=int, default=2, help="Watch interval in seconds")
    p_watch_eval.add_argument("-f", "--format", choices=["md", "json", "html"], default="md", help="Eval report format")

    # validate
    p_validate = sub.add_parser("validate", help="Validate manifest without generating")
    p_validate.add_argument("manifest", nargs="?", default="xp-plugin.yaml")

    # clean
    p_clean = sub.add_parser("clean", help="Remove output directory")
    p_clean.add_argument("-o", "--out", default="out")

    # diff
    p_diff = sub.add_parser("diff", help="Preview changes before transpiling")
    p_diff.add_argument("manifest", nargs="?", default="xp-plugin.yaml")
    p_diff.add_argument("-o", "--out", default="out")
    p_diff.add_argument("-v", "--verbose", action="store_true")

    # import
    p_import = sub.add_parser("import", help="Import an existing plugin directory into an xpkit manifest")
    p_import.add_argument("dir", help="Source plugin directory")
    p_import.add_argument("-o", "--out", default="xp-plugin.yaml", help="Output manifest path")

    # doctor
    p_doctor = sub.add_parser("doctor", help="Check system readiness for all harnesses")

    # eval
    p_eval = sub.add_parser("eval", help="Run eval tests for a manifest")
    p_eval.add_argument("manifest", nargs="?", default="xp-plugin.yaml")
    p_eval.add_argument("--harness", default="", help="Target harness for semantic evals")
    p_eval.add_argument("--model", default="", help="Model for semantic evals")
    p_eval.add_argument("--api-key", default="", help="API key for LLM calls")
    p_eval.add_argument("--cursor-eval", action="store_true", help="Use cursor-plugin-evals if installed (native evals otherwise)")
    p_eval.add_argument("-o", "--output", help="Output file for eval report (JSON)")
    p_eval.add_argument("--format", choices=["json", "md", "html"], default="md", help="Report format")

    # report
    p_report = sub.add_parser("report", help="Generate HTML report from eval JSON")
    p_report.add_argument("json", help="Path to eval JSON file")
    p_report.add_argument("-o", "--out", required=True, help="Output HTML file")

    args = parser.parse_args()

    if args.command == "transpile":
        success = transpile(Path(args.manifest), Path(args.out), args.verbose, args.dry_run)
        sys.exit(0 if success else 1)

    elif args.command == "watch":
        watch_mode(Path(args.manifest), Path(args.out), args.verbose)

    elif args.command == "init":
        out = Path(args.out) if args.out else Path(f"{args.name}.yaml")
        if args.template == "minimal":
            init_scaffold(args.name, out)
        else:
            template_dir = Path(__file__).parent.parent / "templates"
            template_file = template_dir / f"{args.template}.yaml"
            if template_file.exists():
                shutil.copy(str(template_file), str(out))
                print(C.ok(f"Created manifest from {args.template} template: {out}"))
            else:
                print(C.err(f"Template not found: {template_file}"))
                sys.exit(1)

    elif args.command == "watch-eval":
        manifest_path = Path(args.manifest)
        out_dir = Path(".watch-eval-out")
        interval = args.interval
        last_mtime = 0
        print(f"Watching {manifest_path} for evals... (Ctrl-C to stop)")
        while True:
            try:
                if manifest_path.exists() and manifest_path.stat().st_mtime != last_mtime:
                    last_mtime = manifest_path.stat().st_mtime
                    print(f"\nChange detected at {time.strftime('%H:%M:%S')}")
                    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
                    manifest = _normalize_manifest(manifest)
                    from xpkit.eval import run_eval, run_cursor_plugin_evals
                    if args.cursor_eval:
                        report = run_cursor_plugin_evals(manifest_path, out_dir)
                    else:
                        report = run_eval(manifest)
                    from xpkit.eval import render_report
                    print("\n" + render_report(report, args.format))
                    print(f"\nWaiting {interval}s for next change...")
                time.sleep(interval)
            except KeyboardInterrupt:
                print("\nStopped.")
                break

    elif args.command == "validate":
        manifest = yaml.safe_load(Path(args.manifest).read_text(encoding="utf-8"))
        manifest = _normalize_manifest(manifest)
        errors = validate_manifest(manifest)
        if errors:
            print(C.err(f"Validation failed ({len(errors)} errors):"))
            for e in errors:
                print(f"  • {e}")
            sys.exit(1)
        else:
            print(C.ok("Manifest is valid"))

    elif args.command == "clean":
        out = Path(args.out)
        if out.exists():
            shutil.rmtree(out)
            print(C.ok(f"Removed {out}"))
        else:
            print(C.warn(f"{out} does not exist"))

    elif args.command == "diff":
        success = diff_mode(Path(args.manifest), Path(args.out), args.verbose)
        sys.exit(0 if success else 1)

    elif args.command == "import":
        manifest = import_brownfield(Path(args.dir), Path(args.out))
        print(C.ok(f"Imported {len(manifest.get('skills', []))} skills, "
                   f"{len(manifest.get('rules', []))} rules, "
                   f"{len(manifest.get('commands', []))} commands, "
                   f"{len(manifest.get('agents', []))} agents, "
                   f"{len(manifest.get('mcp_servers', []))} mcp servers"))
        print(C.ok(f"Manifest written to {args.out}"))

    elif args.command == "doctor":
        from xpkit.doctor import run_doctor, print_report
        report = run_doctor()
        sys.exit(print_report(report))

    elif args.command == "eval":
        from xpkit.eval import run_eval, run_cursor_plugin_evals
        manifest = yaml.safe_load(Path(args.manifest).read_text(encoding="utf-8"))
        manifest = _normalize_manifest(manifest)
        if args.cursor_eval:
            eval_report = run_cursor_plugin_evals(Path(args.manifest), Path(".cursor-eval-out"))
        else:
            eval_report = run_eval(manifest, harness=args.harness, model=args.model, api_key=args.api_key)
        if args.format == "json":
            output = eval_report.to_json()
        elif args.format == "html":
            output = eval_report.to_html()
        else:
            output = eval_report.to_markdown()
        if args.output:
            Path(args.output).write_text(output, encoding="utf-8")
            print(C.ok(f"Eval report written to {args.output}"))
        else:
            print(output)
        sys.exit(0 if eval_report.failed_count == 0 else 1)

    elif args.command == "report":
        from xpkit.eval import EvalReport
        data = json.loads(Path(args.json).read_text(encoding="utf-8"))
        report = EvalReport(
            manifest_name=data.get("manifest", "unknown"),
            harness=data.get("harness", ""),
            run_id=data.get("runId", ""),
        )
        report.timestamp = data.get("timestamp", "")
        for r in data.get("results", []):
            from xpkit.eval import EvalResult
            report.add(EvalResult(
                name=r["name"],
                passed=r["passed"],
                score=r["score"],
                details=r.get("details", ""),
                metadata=r.get("metadata", {}),
            ))
        Path(args.out).write_text(report.to_html(), encoding="utf-8")
        print(C.ok(f"HTML report written to {args.out}"))


if __name__ == "__main__":
    main()
