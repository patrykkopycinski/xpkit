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


# ── Eval tests ──────────────────────────────────────────────────────────────

from xpkit.eval import EvalReport, EvalResult, run_eval


def test_eval_static_checks() -> None:
    """Test that static eval checks run correctly."""
    manifest = {
        "name": "eval-test-plugin",
        "description": "Plugin with eval tests",
        "version": "0.1.0",
        "skills": [
            {
                "name": "test-skill",
                "description": "A test skill for evaluation purposes here",
                "content": "# Test Skill\n\nInstructions here.",
            }
        ],
    }

    report = run_eval(manifest)
    assert report.manifest_name == "eval-test-plugin"
    assert len(report.results) > 0
    completeness = next((r for r in report.results if r.name == "manifest_completeness"), None)
    assert completeness is not None
    assert completeness.passed


def test_eval_report_json() -> None:
    """Test EvalReport to JSON serialization."""
    report = EvalReport(
        manifest_name="test",
        harness="cursor",
        run_id="test-run",
    )
    report.add(EvalResult(
        name="t1",
        passed=True,
        score=1.0,
        details="All good",
    ))
    report.add(EvalResult(
        name="t2",
        passed=False,
        score=0.5,
        details="Failed",
    ))

    data = report.to_dict()
    assert data["manifest"] == "test"
    assert len(data["results"]) == 2
    assert data["results"][0]["passed"] is True
    assert data["results"][1]["passed"] is False
    assert data["summary"]["passed"] == 1
    assert data["summary"]["failed"] == 1

    json_str = report.to_json()
    assert '"manifest": "test"' in json_str


def test_eval_report_markdown() -> None:
    """Test EvalReport to Markdown generation."""
    report = EvalReport(
        manifest_name="test",
        harness="cursor",
        run_id="test-run",
    )
    report.add(EvalResult(
        name="t1",
        passed=True,
        score=1.0,
        details="All good",
    ))

    md = report.to_markdown()
    assert "# Eval Report: test" in md
    assert "t1" in md
    assert "PASS" in md


def test_eval_report_html() -> None:
    """Test EvalReport to HTML generation."""
    report = EvalReport(
        manifest_name="test",
        harness="cursor",
        run_id="test-run",
    )
    report.add(EvalResult(
        name="t1",
        passed=True,
        score=1.0,
        details="All good",
    ))
    report.add(EvalResult(
        name="t2",
        passed=False,
        score=0.0,
        details="Nope",
    ))

    html = report.to_html()
    assert "<html" in html
    assert "Eval Report" in html
    assert "test" in html
    assert "PASS" in html
    assert "FAIL" in html
    assert "Score:" in html


def test_eval_with_semantic_tests() -> None:
    """Test eval with semantic test definitions in manifest."""
    manifest = {
        "name": "semantic-test",
        "description": "Test",
        "skills": [
            {
                "name": "hello-skill",
                "description": "A hello skill for testing evals",
                "content": "Say hello and be friendly.",
            }
        ],
        "evals": {
            "harness": "claude",
            "tests": [
                {
                    "name": "contains-test",
                    "type": "skill",
                    "target": "hello-skill",
                    "prompt": "Greet me",
                    "expected": [
                        {"evaluator": "contains", "keywords": ["hello"]},
                    ],
                },
            ],
        },
    }

    report = run_eval(manifest)
    semantic = [r for r in report.results if r.name.startswith("semantic:")]
    assert len(semantic) == 1
    assert semantic[0].name == "semantic:contains-test"
    assert isinstance(semantic[0].passed, bool)


def test_eval_result_counts() -> None:
    """Test EvalReport passed/failed count properties."""
    report = EvalReport("test", "cursor")
    report.add(EvalResult("r1", passed=True))
    report.add(EvalResult("r2", passed=True))
    report.add(EvalResult("r3", passed=False))

    assert report.passed_count == 2
    assert report.failed_count == 1


# ── Doctor tests ─────────────────────────────────────────────────────────────

from xpkit.doctor import run_doctor
import json


def test_doctor_runs() -> None:
    """Test doctor module can be imported and produces output."""
    results = run_doctor()
    assert isinstance(results, dict)
    assert "xpkit" in results
    assert "cursor" in results
    assert "claude" in results
    assert "hermes" in results
    assert "pi" in results

    for section_name, checks in results.items():
        assert isinstance(checks, list)
        for check in checks:
            assert "check" in check
            assert "ok" in check
            assert "message" in check


def test_doctor_json_serializable() -> None:
    """Verify doctor output can be rendered as JSON."""
    results = run_doctor()
    json_str = json.dumps(results, default=str)
    assert "xpkit" in json_str
    assert "cursor" in json_str
