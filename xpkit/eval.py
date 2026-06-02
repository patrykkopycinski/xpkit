"""
xpkit/eval.py — Eval framework for testing transpiled artifacts.

Supports static evals (fast, no LLM) and semantic evals (LLM-as-judge).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
import time
import urllib.request
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]


class EvalResult:
    def __init__(self, name: str, passed: bool, score: float = 1.0, details: str = "", metadata: dict | None = None):
        self.name = name
        self.passed = passed
        self.score = score
        self.details = details
        self.metadata = metadata or {}


class EvalReport:
    def __init__(self, manifest_name: str, harness: str, run_id: str = ""):
        self.manifest_name = manifest_name
        self.harness = harness
        self.run_id = run_id or f"eval-{int(time.time())}"
        self.timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.results: list[EvalResult] = []
        self.summary: dict[str, Any] = {}

    def add(self, result: EvalResult) -> None:
        self.results.append(result)

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    def to_dict(self) -> dict:
        return {
            "runId": self.run_id,
            "timestamp": self.timestamp,
            "manifest": self.manifest_name,
            "harness": self.harness,
            "summary": {
                "total": len(self.results),
                "passed": self.passed_count,
                "failed": self.failed_count,
                "score": round(sum(r.score for r in self.results) / max(len(self.results), 1), 2),
            },
            "results": [
                {
                    "name": r.name,
                    "passed": r.passed,
                    "score": r.score,
                    "details": r.details,
                    "metadata": r.metadata,
                }
                for r in self.results
            ],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    def to_markdown(self) -> str:
        lines = [
            f"# Eval Report: {self.manifest_name}",
            "",
            f"**Harness:** {self.harness}  ",
            f"**Run ID:** {self.run_id}  ",
            f"**Timestamp:** {self.timestamp}  ",
            "",
            "## Summary",
            "",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Total | {len(self.results)} |",
            f"| Passed | {self.passed_count} |",
            f"| Failed | {self.failed_count} |",
            f"| Score | {round(sum(r.score for r in self.results) / max(len(self.results), 1), 2)} |",
            "",
            "## Results",
            "",
            "| Test | Status | Score | Details |",
            "|------|--------|-------|---------|",
        ]
        for r in self.results:
            status = "PASS" if r.passed else "FAIL"
            details = r.details.replace("|", "\\|").replace("\n", " ")[:80]
            lines.append(f"| {r.name} | {status} | {r.score} | {details} |")
        lines.append("")
        return "\n".join(lines)

    def to_html(self) -> str:
        d = self.to_dict()
        rows = ""
        for r in d["results"]:
            cls = "pass" if r["passed"] else "fail"
            rows += f"""
            <tr class="{cls}">
                <td>{r['name']}</td>
                <td>{'PASS' if r['passed'] else 'FAIL'}</td>
                <td>{r['score']}</td>
                <td>{r['details'][:200]}</td>
            </tr>
"""
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Eval Report</title>
<style>
body {{ font-family: system-ui; max-width: 1000px; margin: 2rem auto; padding: 0 1rem; background: #0d1117; color: #c9d1d9; }}
h1 {{ color: #58a6ff; }}
table {{ width: 100%; border-collapse: collapse; margin: 1rem 0; }}
th, td {{ padding: .75rem; text-align: left; border-bottom: 1px solid #30363d; }}
th {{ color: #8b949e; }}
.pass {{ color: #3fb950; }}
.fail {{ color: #f78166; }}
.summary {{ background: #161b22; padding: 1rem; border-radius: 8px; margin: 1rem 0; }}
</style></head><body>
<h1>Eval Report: {d['manifest']}</h1>
<div class="summary">
<p><strong>Harness:</strong> {d['harness']} | <strong>Run ID:</strong> {d['runId']} | <strong>Timestamp:</strong> {d['timestamp']}</p>
<p><strong>Total:</strong> {d['summary']['total']} | <strong>Passed:</strong> {d['summary']['passed']} | <strong>Failed:</strong> {d['summary']['failed']} | <strong>Score:</strong> {d['summary']['score']}</p>
</div>
<table>
<tr><th>Test</th><th>Status</th><th>Score</th><th>Details</th></tr>
{rows}
</table>
</body></html>"""


def _call_llm(prompt: str, system: str = "", model: str = "", api_key: str = "", max_tokens: int = 500) -> tuple[str, int, int]:
    """Call an LLM via LiteLLM or direct OpenAI-compatible API."""
    import sys
    import io
    # Try LiteLLM first (if installed) — suppress noisy error output
    try:
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = io.StringIO()
        sys.stderr = io.StringIO()
        import litellm
        response = litellm.completion(
            model=model or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": system} if system else {},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            api_key=api_key or os.environ.get("LITELLM_API_KEY") or os.environ.get("OPENAI_API_KEY"),
        )
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        text = response.choices[0].message.content or ""
        usage = response.usage or {}
        return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    except ImportError:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        pass
    except Exception as e:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        return f"[ERROR: LLM call failed: {e}]", 0, 0

    # Fallback: urllib to OpenAI-compatible endpoint
    key = api_key or os.environ.get("OPENAI_API_KEY", "")
    if not key:
        return "[ERROR: No LLM API key. Set OPENAI_API_KEY or install litellm.]", 0, 0

    url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions"
    payload = {
        "model": model or "gpt-4o-mini",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
    }
    if system:
        payload["messages"].insert(0, {"role": "system", "content": system})

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer *** "        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"] if data.get("choices") else ""
            usage = data.get("usage", {})
            return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    except Exception as e:
        return f"[ERROR: LLM call failed: {e}]", 0, 0


def run_static_evals(manifest: dict, report: EvalReport) -> None:
    """Run fast static checks that require no LLM calls."""
    components = ["skills", "rules", "commands", "agents", "hooks", "mcp_servers"]
    present = [c for c in components if manifest.get(c)]
    report.add(EvalResult(
        name="manifest_completeness",
        passed=len(present) >= 1,
        score=min(len(present) / 3, 1.0),
        details=f"Present components: {', '.join(present) if present else 'none'}",
        metadata={"present": present, "expected": components},
    ))

    skills = manifest.get("skills", [])
    skills_with_desc = sum(1 for s in skills if len(s.get("description", "")) > 20)
    report.add(EvalResult(
        name="skill_descriptions",
        passed=skills_with_desc == len(skills) if skills else True,
        score=skills_with_desc / max(len(skills), 1),
        details=f"{skills_with_desc}/{len(skills)} skills have descriptions > 20 chars",
        metadata={"skills_with_desc": skills_with_desc, "total_skills": len(skills)},
    ))

    rules = manifest.get("rules", [])
    valid_globs = sum(1 for r in rules if isinstance(r.get("globs"), list))
    report.add(EvalResult(
        name="rule_globs_valid",
        passed=valid_globs == len(rules) if rules else True,
        score=valid_globs / max(len(rules), 1),
        details=f"{valid_globs}/{len(rules)} rules have valid globs arrays",
        metadata={"valid_globs": valid_globs, "total_rules": len(rules)},
    ))

    commands = manifest.get("commands", [])
    has_prompt = sum(1 for c in commands if c.get("prompt"))
    report.add(EvalResult(
        name="command_prompts",
        passed=has_prompt == len(commands) if commands else True,
        score=has_prompt / max(len(commands), 1),
        details=f"{has_prompt}/{len(commands)} commands have prompts",
        metadata={"has_prompt": has_prompt, "total_commands": len(commands)},
    ))

    agents = manifest.get("agents", [])
    valid_agents = sum(1 for a in agents if a.get("model") and a.get("content"))
    report.add(EvalResult(
        name="agent_frontmatter",
        passed=valid_agents == len(agents) if agents else True,
        score=valid_agents / max(len(agents), 1),
        details=f"{valid_agents}/{len(agents)} agents have model and content",
        metadata={"valid_agents": valid_agents, "total_agents": len(agents)},
    ))

    servers = manifest.get("mcp_servers", [])
    valid_mcp = sum(1 for s in servers if s.get("command"))
    report.add(EvalResult(
        name="mcp_server_commands",
        passed=valid_mcp == len(servers) if servers else True,
        score=valid_mcp / max(len(servers), 1),
        details=f"{valid_mcp}/{len(servers)} MCP servers have commands",
        metadata={"valid_mcp": valid_mcp, "total_mcp": len(servers)},
    ))

    names: dict[str, list[str]] = {
        "skills": [s.get("name", "") for s in skills],
        "rules": [r.get("name", "") for r in rules],
        "commands": [c.get("name", "") for c in commands],
        "agents": [a.get("name", "") for a in agents],
    }
    duplicates = []
    for category, name_list in names.items():
        seen = set()
        for name in name_list:
            if name in seen:
                duplicates.append((category, name))
            seen.add(name)
    report.add(EvalResult(
        name="no_duplicate_names",
        passed=len(duplicates) == 0,
        score=1.0 if not duplicates else 0.0,
        details="No duplicates" if not duplicates else f"Duplicates: {duplicates}",
        metadata={"duplicates": duplicates},
    ))


def run_semantic_evals(manifest: dict, report: EvalReport, harness: str = "", model: str = "", api_key: str = "") -> None:
    """Run LLM-powered evals from manifest evals section."""
    evals_config = manifest.get("evals", {})
    tests = evals_config.get("tests", [])
    if not tests:
        report.add(EvalResult(
            name="semantic_evals",
            passed=True,
            score=1.0,
            details="No semantic evals defined in manifest",
        ))
        return

    for test in tests:
        name = test.get("name", "unnamed")
        target_type = test.get("type", "skill")
        target_name = test.get("target", "")
        prompt = test.get("prompt", "")
        expected = test.get("expected", [])

        content = ""
        if target_type == "skill":
            for s in manifest.get("skills", []):
                if s.get("name") == target_name or not target_name:
                    content = s.get("content", "")
                    target_name = s.get("name", target_name)
                    break
        elif target_type == "rule":
            for r in manifest.get("rules", []):
                if r.get("name") == target_name or not target_name:
                    content = r.get("content", "")
                    target_name = r.get("name", target_name)
                    break
        elif target_type == "agent":
            for a in manifest.get("agents", []):
                if a.get("name") == target_name or not target_name:
                    content = a.get("content", a.get("system_prompt", ""))
                    target_name = a.get("name", target_name)
                    break

        if not content:
            report.add(EvalResult(
                name=f"semantic:{name}",
                passed=False,
                score=0.0,
                details=f"Target '{target_name}' of type '{target_type}' not found",
            ))
            continue

        if not prompt:
            report.add(EvalResult(
                name=f"semantic:{name}",
                passed=False,
                score=0.0,
                details="Test missing prompt",
            ))
            continue

        system = f"You are an AI assistant following these instructions:\n\n{content}"
        response, in_tokens, out_tokens = _call_llm(prompt, system=system, model=model, api_key=api_key)

        test_passed = True
        test_score = 1.0
        details_parts = [f"Response: {response[:200]}..." if len(response) > 200 else f"Response: {response}"]

        for criterion in expected:
            evaluator = criterion.get("evaluator", "")
            criterion_passed = True
            criterion_score = 1.0
            criterion_details = ""

            if evaluator == "contains":
                keywords = criterion.get("keywords", [])
                missing = [kw for kw in keywords if kw.lower() not in response.lower()]
                criterion_passed = len(missing) == 0
                criterion_score = (len(keywords) - len(missing)) / max(len(keywords), 1)
                criterion_details = f"keywords: {', '.join(keywords)}; missing: {', '.join(missing) if missing else 'none'}"

            elif evaluator == "regex":
                pattern = criterion.get("pattern", "")
                match = re.search(pattern, response, re.IGNORECASE)
                criterion_passed = bool(match)
                criterion_score = 1.0 if match else 0.0
                criterion_details = f"pattern: {pattern}; matched: {bool(match)}"

            elif evaluator == "llm_judge":
                criteria = criterion.get("criteria", "")
                threshold = criterion.get("threshold", 0.7)
                judge_prompt = textwrap.dedent(f"""\
                    Evaluate the following response against the criteria.
                    Respond with ONLY a JSON object in this exact format:
                    {{"score": <float 0-1>, "reason": "<explanation>"}}

                    Criteria: {criteria}

                    Response to evaluate:
                    {response}
                """)
                judge_response, _, _ = _call_llm(judge_prompt, model=model, api_key=api_key, max_tokens=300)
                try:
                    json_match = re.search(r'\{[^}]+\}', judge_response)
                    if json_match:
                        judge_data = json.loads(json_match.group())
                        criterion_score = float(judge_data.get("score", 0))
                        criterion_passed = criterion_score >= threshold
                        criterion_details = judge_data.get("reason", "no reason given")
                    else:
                        criterion_score = 0.0
                        criterion_passed = False
                        criterion_details = f"Could not parse judge response: {judge_response[:100]}"
                except (json.JSONDecodeError, ValueError) as e:
                    criterion_score = 0.0
                    criterion_passed = False
                    criterion_details = f"Judge parse error: {e}"

            elif evaluator == "not_contains":
                forbidden = criterion.get("keywords", [])
                found = [kw for kw in forbidden if kw.lower() in response.lower()]
                criterion_passed = len(found) == 0
                criterion_score = 1.0 if not found else 0.0
                criterion_details = f"forbidden: {', '.join(forbidden)}; found: {', '.join(found) if found else 'none'}"

            elif evaluator == "length":
                min_len = criterion.get("min", 0)
                max_len = criterion.get("max", 100000)
                actual = len(response)
                criterion_passed = min_len <= actual <= max_len
                criterion_score = 1.0 if criterion_passed else max(0, min(actual / max_len, 1.0) if actual < min_len else min_len / actual)
                criterion_details = f"length: {actual}; expected [{min_len}, {max_len}]"

            else:
                criterion_details = f"Unknown evaluator: {evaluator}"
                criterion_passed = False
                criterion_score = 0.0

            test_passed = test_passed and criterion_passed
            test_score = min(test_score, criterion_score)
            details_parts.append(f"  [{evaluator}] {'ok' if criterion_passed else 'fail'} {criterion_details}")

        report.add(EvalResult(
            name=f"semantic:{name}",
            passed=test_passed,
            score=round(test_score, 2),
            details="\n".join(details_parts),
            metadata={"target": target_name, "type": target_type, "tokens_in": in_tokens, "tokens_out": out_tokens},
        ))


def run_eval(manifest: dict, harness: str = "", model: str = "", api_key: str = "") -> EvalReport:
    """Run full eval suite for a manifest (native xpkit evals)."""
    report = EvalReport(
        manifest_name=manifest.get("name", "unknown"),
        harness=harness or "static",
        run_id=f"eval-{int(time.time())}",
    )

    run_static_evals(manifest, report)

    evals_config = manifest.get("evals", {})
    if evals_config.get("tests"):
        report.harness = harness or evals_config.get("harness", "claude")
        run_semantic_evals(manifest, report, harness=harness, model=model, api_key=api_key)

    return report


def run_cursor_plugin_evals(manifest_path: Path, out_dir: Path) -> EvalReport:
    """Delegate to cursor-plugin-evals if installed. Transpiles manifest first."""
    report = EvalReport(
        manifest_name=manifest_path.stem,
        harness="cursor-plugin-evals",
        run_id=f"cpe-eval-{int(time.time())}",
    )

    # Build transpiled output first (cursor-plugin-evals expects native plugin structure)
    from xpkit.transpile import transpile
    transpile(manifest_path, out_dir)

    # Try to find cursor-plugin-evals binary
    for cmd in [
        "cursor-plugin-evals",
        "./node_modules/.bin/cursor-plugin-evals",
        "npx cursor-plugin-evals",
    ]:
        try:
            result = subprocess.run(
                cmd.split() + ["doctor"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                report.add(EvalResult(
                    name="cursor-plugin-evals_available",
                    passed=True,
                    score=1.0,
                    details=f"Found: {cmd}",
                ))
                try:
                    run_result = subprocess.run(
                        cmd.split() + ["run", str(out_dir)],
                        capture_output=True,
                        text=True,
                        timeout=300,
                    )
                    report.add(EvalResult(
                        name="cursor-plugin-evals_run",
                        passed=run_result.returncode == 0,
                        score=1.0 if run_result.returncode == 0 else 0.0,
                        details=run_result.stdout[-500:] if len(run_result.stdout) > 500 else run_result.stdout,
                    ))
                except subprocess.TimeoutExpired:
                    report.add(EvalResult(
                        name="cursor-plugin-evals_run",
                        passed=False,
                        score=0.0,
                        details="Timed out after 300s",
                    ))
                return report
        except FileNotFoundError:
            continue

    report.add(EvalResult(
        name="cursor-plugin-evals_available",
        passed=False,
        score=0.0,
        details="cursor-plugin-evals not found. Install: npm install cursor-plugin-evals",
    ))
    return report


def run_cursor_plugin_evals_external(manifest_path: Path, scope: str = "") -> EvalReport:
    """Run cursor-plugin-evals in external evaluation mode."""
    report = EvalReport(
        manifest_name="external-eval",
        harness="cursor-plugin-evals",
        run_id=f"cpe-ext-{int(time.time())}",
    )

    for cmd_prefix in ["cursor-plugin-evals", "npx cursor-plugin-evals", "./node_modules/.bin/cursor-plugin-evals"]:
        cmd_check = cmd_prefix.split() + ["--help"]
        result = subprocess.run(cmd_check, capture_output=True, text=True, timeout=10)
        if result.returncode == 0 and "external-init" in result.stdout:
            # Found cursor-plugin-evals with external eval support
            workspace_name = manifest_path.stem
            if scope:
                workspace_name += f"-{scope.replace('/', '-')}"
            init_cmd = cmd_prefix.split() + [
                "external-init",
                "--external", str(manifest_path.parent),
                "--workspace", f"workspaces/{workspace_name}",
            ]
            if scope:
                init_cmd += ["--scope", scope]

            init_result = subprocess.run(init_cmd, capture_output=True, text=True, timeout=30)
            if init_result.returncode == 0:
                run_cmd = cmd_prefix.split() + [
                    "run",
                    "-c", f"workspaces/{workspace_name}/plugin-eval.yaml",
                ]
                run_result = subprocess.run(run_cmd, capture_output=True, text=True, timeout=600)
                report.add(EvalResult(
                    name="cursor-plugin-evals_external",
                    passed=run_result.returncode == 0,
                    score=1.0 if run_result.returncode == 0 else 0.0,
                    details=run_result.stdout[-1000:] if len(run_result.stdout) > 1000 else run_result.stdout,
                ))
            else:
                report.add(EvalResult(
                    name="cursor-plugin-evals_external_init",
                    passed=False,
                    score=0.0,
                    details=init_result.stderr[-500:] if len(init_result.stderr) > 500 else init_result.stderr,
                ))
            return report

    report.add(EvalResult(
        name="cursor-plugin-evals_available",
        passed=False,
        score=0.0,
        details="cursor-plugin-evals not found or too old (needs external-init support).",
    ))
    return report
