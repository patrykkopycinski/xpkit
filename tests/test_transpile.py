"""Tests for xpkit transpiler."""

import tempfile
from pathlib import Path

import pytest
import yaml

from xpkit.transpile import (
    C,
    clean_dir,
    diff_mode,
    init_scaffold,
    transpile,
    validate_manifest,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def minimal_manifest() -> dict:
    return {
        "name": "test-plugin",
        "description": "A test plugin",
        "version": "0.1.0",
        "skills": [
            {
                "name": "test-skill",
                "description": "A test skill",
                "content": "# Test\n\nInstructions here.",
            }
        ],
    }


@pytest.fixture
def full_manifest() -> dict:
    return {
        "name": "security-product-gate",
        "description": "Cross-harness product intelligence gates",
        "version": "1.2.0",
        "author": "Test Author",
        "skills": [
            {
                "name": "security-product-gate",
                "description": "Product intelligence gate",
                "content": "# Gate\n\nResearch competitors.\n",
                "hermes": {"category": "security"},
            }
        ],
        "rules": {
            "cursor": [
                {
                    "name": "security-codebase",
                    "type": "always",
                    "content": "# Security\n- Never log secrets.\n",
                }
            ],
            "claude": [
                {
                    "name": "security-first",
                    "type": "always",
                    "content": "# Security\n- Never log secrets.\n",
                }
            ],
        },
        "commands": [
            {
                "name": "security-gate",
                "description": "Run gate",
                "prompt": "# Gate\nRun it.\n",
            }
        ],
        "hooks": [
            {
                "event": "PreToolUse",
                "description": "Block destructive commands",
                "cursor": {"command": "scripts/block.sh", "matcher": "bash"},
                "claude": {"type": "command", "command": "scripts/block.sh", "matcher": "Bash"},
                "pi": {
                    "extension": 'pi.on("tool_call", async (event, ctx) => { return { block: true }; });'
                },
            }
        ],
        "mcp_servers": [
            {
                "name": "elastic-api",
                "command": "node",
                "args": ["server.mjs"],
                "env": {"API_KEY": "{{env.ELASTIC_API_KEY}}"},
            }
        ],
        "agents": {
            "claude": [
                {
                    "name": "security-reviewer",
                    "model": "sonnet",
                    "effort": "high",
                    "maxTurns": 20,
                    "description": "Security reviewer",
                    "system_prompt": "You review code.",
                }
            ]
        },
        "output_styles": {
            "claude": [
                {
                    "name": "Security First",
                    "description": "Security tone",
                    "keep_coding_instructions": True,
                    "content": "You are security-focused.\n",
                }
            ]
        },
        "pi": {
            "extensions": [
                {
                    "name": "security-gate",
                    "commands": [
                        {
                            "name": "security-gate",
                            "description": "Run gate",
                            "handler": 'reply("done", ctx);',
                        }
                    ],
                    "hooks": [
                        {
                            "event": "before_agent_start",
                            "handler": 'return { systemPrompt: "test" };',
                        }
                    ]
                }
            ]
        },
    }


# ── Validation tests ────────────────────────────────────────────────────────

def test_validate_manifest_minimal(minimal_manifest: dict) -> None:
    errors = validate_manifest(minimal_manifest)
    assert errors == []


def test_validate_manifest_missing_name() -> None:
    errors = validate_manifest({"description": "test"})
    assert any("missing required field 'name'" in e for e in errors)


def test_validate_manifest_missing_description() -> None:
    errors = validate_manifest({"name": "test"})
    assert any("missing required field 'description'" in e for e in errors)


def test_validate_manifest_empty() -> None:
    errors = validate_manifest({})
    assert len(errors) >= 2


def test_validate_manifest_invalid_skill() -> None:
    errors = validate_manifest({
        "name": "test",
        "description": "test",
        "skills": [{"name": "skill1"}],  # missing description and content
    })
    assert any("missing 'description'" in e for e in errors)
    assert any("missing 'content'" in e for e in errors)


def test_validate_manifest_pass_rule() -> None:
    errors = validate_manifest({
        "name": "test",
        "description": "test",
        "rules": {"claude": ["pass"]},
    })
    assert errors == []


# ── Transpile tests ─────────────────────────────────────────────────────────

def test_transpile_minimal(minimal_manifest: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump(minimal_manifest), encoding="utf-8")

        success = transpile(manifest_path, out_dir, verbose=False)
        assert success

        # Check skills in all harnesses
        for harness in ("cursor", "claude", "hermes", "pi"):
            skill_path = out_dir / harness / "skills" / "test-skill" / "SKILL.md"
            if harness == "hermes":
                skill_path = out_dir / harness / "skills" / "general" / "test-skill" / "SKILL.md"
            assert skill_path.exists(), f"Missing: {skill_path}"


def test_transpile_full(full_manifest: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump(full_manifest), encoding="utf-8")

        success = transpile(manifest_path, out_dir, verbose=False)
        assert success

        # Cursor rules
        assert (out_dir / "cursor" / "rules" / "security-codebase.mdc").exists()

        # Claude output-styles (from rule + explicit)
        assert (out_dir / "claude" / "output-styles" / "security-first.md").exists()
        assert (out_dir / "claude" / "output-styles" / "security-first.md").exists()

        # Commands
        assert (out_dir / "cursor" / "commands" / "security-gate.md").exists()
        assert (out_dir / "claude" / "commands" / "security-gate.md").exists()

        # pi extensions
        assert (out_dir / "pi" / "src" / "extensions" / "xp-commands.mjs").exists()
        assert (out_dir / "pi" / "src" / "extensions" / "xp-hooks.mjs").exists()

        # Hooks
        assert (out_dir / "cursor" / "hooks.json").exists()
        assert (out_dir / "claude" / "hooks" / "hooks.json").exists()

        # MCP
        assert (out_dir / "cursor" / "mcp.json").exists()
        assert (out_dir / "claude" / ".mcp.json").exists()
        assert (out_dir / "pi" / "mcp.json").exists()
        assert (out_dir / "hermes" / "install-mcp.sh").exists()

        # Agents
        assert (out_dir / "claude" / "agents" / "security-reviewer.md").exists()

        # Plugin manifest
        assert (out_dir / "claude" / ".claude-plugin" / "plugin.json").exists()

        # Hermes skill in correct category
        assert (out_dir / "hermes" / "skills" / "security" / "security-product-gate" / "SKILL.md").exists()

        # README
        assert (out_dir / "README.md").exists()

        # Install scripts
        for harness in ("cursor", "claude", "hermes", "pi"):
            assert (out_dir / harness / "install.sh").exists()


def test_transpile_dry_run(minimal_manifest: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump(minimal_manifest), encoding="utf-8")

        success = transpile(manifest_path, out_dir, verbose=False, dry_run=True)
        assert success
        assert not out_dir.exists() or not any(out_dir.iterdir())


def test_transpile_invalid_manifest() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump({"description": "no name"}), encoding="utf-8")

        success = transpile(manifest_path, out_dir, verbose=False)
        assert not success


# ── Init tests ──────────────────────────────────────────────────────────────

def test_init_scaffold() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "xp-plugin.yaml"
        init_scaffold("my-plugin", out_path)
        assert out_path.exists()
        manifest = yaml.safe_load(out_path.read_text(encoding="utf-8"))
        assert manifest["name"] == "my-plugin"
        assert "skills" in manifest
        assert "rules" in manifest
        assert "commands" in manifest
        assert "hooks" in manifest
        assert "mcp_servers" in manifest
        assert "agents" in manifest
        assert "output_styles" in manifest


# ── Diff tests ──────────────────────────────────────────────────────────────

def test_diff_mode_no_changes(full_manifest: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump(full_manifest), encoding="utf-8")

        # First transpile
        transpile(manifest_path, out_dir, verbose=False)

        # Diff with same manifest should show no changes
        success = diff_mode(manifest_path, out_dir, verbose=False)
        assert success


def test_diff_mode_with_changes(full_manifest: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "xp-plugin.yaml"
        out_dir = Path(tmp) / "out"
        manifest_path.write_text(yaml.dump(full_manifest), encoding="utf-8")

        # First transpile
        transpile(manifest_path, out_dir, verbose=False)

        # Modify manifest
        modified = dict(full_manifest)
        modified["skills"] = [
            {
                "name": "new-skill",
                "description": "A new skill",
                "content": "# New\n\nNew content.",
            }
        ]
        manifest_path.write_text(yaml.dump(modified), encoding="utf-8")

        # Diff should detect changes
        success = diff_mode(manifest_path, out_dir, verbose=False)
        assert success


# ── Misc tests ──────────────────────────────────────────────────────────────

def test_clean_dir() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test_dir"
        path.mkdir()
        (path / "file.txt").write_text("hello")
        clean_dir(path)
        assert path.exists()
        assert not any(path.iterdir())


def test_colors() -> None:
    assert C.ok("test").startswith(C.GREEN)
    assert C.err("test").startswith(C.RED)
    assert C.warn("test").startswith(C.YELLOW)
