# xpkit

**Cross-Platform Plugin Transpiler v2**

> One manifest. Four AI coding harnesses. Zero manual duplication.

---

## What is xpkit?

xpkit lets you define plugins, skills, rules, commands, agents, MCP servers, LSP servers, hooks, output styles, monitors, themes, and settings in a single YAML manifest. It transpiles those definitions into native artifacts for:

| Harness | Directory |
|---------|-----------|
| **Cursor** | `.cursor/`, `.cursor-plugin/` |
| **Claude Code** | `.claude-plugin/`, `skills/`, `commands/`, etc. |
| **Hermes** | `~/.hermes/skills/` |
| **pi** | `src/extensions/*.mjs`, `skills/` |

No more maintaining four copies of the same skill. No more drift when you update a rule in Cursor but forget Claude Code. Edit the manifest once, run `xpkit transpile`, and every harness gets the update.

---

## Installation

```bash
git clone https://github.com/patrykkopycinski/xpkit.git
cd xpkit
pip install -e ".[dev]"

# Verify
xpkit --help
```

---

## Quick Start

### 1. Scaffold a manifest

```bash
xpkit init security-product-gate
# Creates security-product-gate.yaml
```

### 2. Edit the manifest

```yaml
name: security-product-gate
description: Security product gate for Elastic Security
version: "1.0.0"
license: MIT
keywords: [security, elastic, detection]
category: dev-tools

skills:
  - name: detection-rules
    description: Validate detection rules
    content: |
      # Detection Rules
      ...

rules:
  - name: security-first
    description: Security-first practices
    globs: ["*"]
    content: |
      - Never expose credentials in code
      - ...

commands:
  - name: /security-gate
    description: Run the security product gate
    prompt: |
      Run the security product gate on the current PR.
    cursor:
      id: security-gate
      category: Workflow

agents:
  - name: security-reviewer
    description: Reviews security PRs
    model: sonnet
    effort: high
    maxTurns: 30
    tools: [mcp, bash]
    content: |
      You are a security reviewer. Review PRs for security issues.

mcp_servers:
  - name: kibana
    command: node
    args: ["mcp-server.js"]
    env:
      KIBANA_URL: "{{env.KIBANA_URL}}"

hooks:
  - event: PermissionRequest
    cursor:
      command: echo "Permission requested"
      matcher: always
    claude:
      type: command
      command: echo "Permission requested"
      matcher: always

output_styles:
  claude:
    - name: security-first
      description: Security-first tone
      keep_coding_instructions: true
      content: |
        Always prioritize security in your responses.

monitors:
  - name: security-monitor
    command: node monitor.js
    description: Monitor security events

themes:
  - name: elastic-dark
    base: dark
    overrides:
      primary: "#6092C0"

settings:
  auto-approve-non-destructive: true

bin:
  - name: setup-security
    content: |
      #!/usr/bin/env bash
      echo "Setting up security..."
    executable: true

pi:
  extensions:
    - name: security-gate
      commands:
        - name: security-gate
          description: Run gate
          handler: |
            console.log("Running gate...");
      hooks:
        - event: before_agent_start
          handler: |
            return { systemPrompt: "Security first." };
```

### 3. Transpile

```bash
xpkit transpile security-product-gate.yaml -o out/ --verbose
```

Output:
```
✅ Transpile complete: 28 files total
  Cursor:  9 files
  Claude:  11 files
  Hermes:  4 files
  pi:      6 files
```

### 4. Install

```bash
cd out/cursor && ./install.sh   # → .cursor/
cd out/claude && ./install.sh   # → ~/.claude/skills/<name>/
cd out/hermes && ./install.sh   # → ~/.hermes/skills/
cd out/pi && ./install.sh       # → src/extensions/
```

---

## CLI Reference

```
xpkit transpile [manifest] [-o out] [-v] [--dry-run]
xpkit watch     [manifest] [-o out] [-v]
xpkit init      [name] [-o path]
xpkit validate  [manifest]
xpkit clean     [-o out]
xpkit diff      [manifest] [-o out] [-v]
xpkit import    [dir] [-o manifest.yaml]
xpkit eval      [manifest] [--format md|json|html] [-o report]
xpkit report    eval.json -o report.html
xpkit doctor
```

| Command | Description |
|---------|-------------|
| `transpile` | Generate native artifacts for all harnesses |
| `watch` | Rebuild on manifest change |
| `init` | Scaffold a starter manifest |
| `validate` | Validate manifest without generating |
| `clean` | Remove output directory |
| `diff` | Preview changes before transpiling |
| `import` | Import an existing plugin into a manifest |
| `eval` | Run eval tests (static + semantic) |
| `report` | Generate HTML report from eval JSON |
| `doctor` | Check system readiness for all harnesses |

---

## Manifest Schema

### Top-level fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | ✅ | Plugin slug (kebab-case) |
| `displayName` | ❌ | Human-readable name |
| `description` | ✅ | Short description |
| `version` | ❌ | Semver (default: 0.1.0) |
| `author` | ❌ | String or dict `{name, email, url}` |
| `license` | ❌ | SPDX identifier |
| `keywords` | ❌ | List of keywords |
| `category` | ❌ | Plugin category |
| `tags` | ❌ | List of tags |
| `homepage` | ❌ | Project homepage URL |
| `repository` | ❌ | Repository URL |
| `defaultEnabled` | ❌ | Enable by default in Claude Code |
| `dependencies` | ❌ | Plugin dependencies |
| `userConfig` | ❌ | User-configurable settings schema |

### Components

| Component | Type | Description |
|-----------|------|-------------|
| `skills` | list | Reusable knowledge modules (portable to all) |
| `rules` | list | File-scoped system prompts for Cursor |
| `commands` | list | Slash commands |
| `agents` | list | Subagent definitions |
| `hooks` | list | Event hooks |
| `mcp_servers` | list | MCP server configs |
| `lsp_servers` | list | LSP server configs |
| `output_styles` | object | Claude output styles (keyed by harness) |
| `monitors` | list | Background monitors (Claude experimental) |
| `themes` | list | Color themes (Claude experimental) |
| `settings` | dict | Default settings |
| `bin` | list | Executable scripts |
| `pi.extensions` | list | pi `.mjs` extensions |

### Per-harness overrides

Every component supports per-harness overrides:

```yaml
skills:
  - name: my-skill
    description: Core skill
    content: |
      # Universal skill content
    cursor:
      description: Extended description for Cursor
    hermes:
      category: security
    pi:
      description: pi-specific description
```

For `rules` and `agents`, the harness is implied:
- `rules` → Cursor (`.mdc`) and Claude (output-styles)
- `agents` → Claude + Cursor

### Hooks

```yaml
hooks:
  - event: SessionStart
    cursor:
      command: echo "Session started"
      matcher: always
    claude:
      type: command
      command: echo "Session started"
      matcher: always
```

**Claude hook events:** `SessionStart`, `Setup`, `UserPromptSubmit`, `UserPromptExpansion`, `PreToolUse`, `PermissionRequest`, `PermissionDenied`, `PostToolUse`, `PostToolUseFailure`, `PostToolBatch`, `Notification`, `MessageDisplay`, `SubagentStart`, `SubagentStop`, `TaskCreated`, `TaskCompleted`, `Stop`, `StopFailure`, `PreCompact`, `PostCompact`, `Elicitation`, `ElicitationResult`, `SessionEnd`, `TeammateIdle`, `InstructionsLoaded`, `ConfigChange`, `CwdChanged`, `FileChanged`, `WorktreeCreate`, `WorktreeRemove`

**Claude hook types:** `command`, `http`, `mcp_tool`, `prompt`, `agent`

### pi Extensions

```yaml
pi:
  extensions:
    - name: my-extension
      commands:
        - name: my-cmd
          description: Does something
          handler: |
            console.log("Hello from pi");
      hooks:
        - event: before_agent_start
          handler: |
            return { systemPrompt: "Security first." };
```

**pi hook events:** `before_agent_start`, `user_bash`, `tool_call`, `turn_end`, `agent_end`, `before_provider_request`

---

## Brownfield Import

Already have a plugin? Import it and get a unified manifest:

```bash
# Import from an existing Cursor/Claude plugin directory
xpkit import ./my-cursor-plugin -o xp-plugin.yaml

# Then transpile back to all harnesses
xpkit transpile xp-plugin.yaml -o out/
```

`xpkit import` discovers:
- `skills/` — SKILL.md files (recursive)
- `rules/` — `.mdc` files
- `commands/` — `.md` files
- `agents/` — `.md` files with frontmatter
- `mcp.json` / `.mcp.json` — MCP server configs
- `.cursor-plugin/plugin.json` or `.claude-plugin/plugin.json` — Metadata

Tested against:
- **elastic-cursor-plugin** → 49 skills, 10 rules, 17 commands, 4 agents, 2 MCP servers
- **agent-skills-sandbox** → 46 skills, 2 agents

---

## Doctor

Check system readiness for all harnesses before you start:

```bash
xpkit doctor
```

Reports:
- Python version and install path
- Node.js version and install path
- xpkit installation status
- Cursor IDE detected?
- Claude Code CLI detected?
- Hermes CLI detected?
- pi CLI detected?

Use this in CI or onboarding docs to verify prerequisites.

---

## Eval Framework

xpkit includes a built-in eval framework to test your skills, rules, and agents.

### Static Evals (fast, no LLM)

Run instantly to check manifest quality:

```bash
xpkit eval src/xp-plugin.yaml --format md
```

Checks:
- Manifest completeness (are there skills/rules/commands?)
- Skill descriptions (all >20 chars?)
- Rule globs validity
- Command prompts present
- Agent frontmatter
- MCP server commands
- No duplicate names

### Semantic Evals (LLM-powered)

Define eval tests in your manifest:

```yaml
evals:
  harness: claude
  tests:
    - name: my-skill-test
      type: skill
      target: my-skill-name
      prompt: "Test prompt here"
      expected:
        - evaluator: contains
          keywords: ["expected", "words"]
        - evaluator: llm_judge
          criteria: "Does the response meet quality standards?"
          threshold: 0.7
```

**Evaluator types:**

| Evaluator | What it checks |
|-----------|---------------|
| `contains` | Response must contain all keywords |
| `not_contains` | Response must NOT contain forbidden words |
| `regex` | Response matches regex pattern |
| `llm_judge` | Another LLM scores quality (0-1) |
| `length` | Response length within bounds |

Run semantic evals:

```bash
# Requires OPENAI_API_KEY or LITELLM_API_KEY
xpkit eval src/xp-plugin.yaml --format html -o eval-report.html
```

Generate HTML report from existing eval JSON:

```bash
xpkit report eval-results.json -o report.html
```

---

## Capability Matrix

| Capability | Cursor | Claude Code | Hermes | pi |
|------------|--------|-------------|--------|-----|
| Skills | ✅ | ✅ | ✅ | ✅ |
| Rules | ✅ | ✅ (output-styles) | ❌ | ❌ |
| Commands | ✅ | ✅ | ❌ | ✅ |
| Agents | ✅ | ✅ | ❌ | ❌ |
| Hooks | ✅ | ✅ | ❌ | ✅ |
| MCP Servers | ✅ | ✅ | ✅ (install script) | ✅ |
| LSP Servers | ✅ | ✅ | ❌ | ❌ |
| Output Styles | ❌ | ✅ | ❌ | ❌ |
| Monitors | ❌ | ✅ (experimental) | ❌ | ❌ |
| Themes | ❌ | ✅ (experimental) | ❌ | ❌ |
| Settings | ❌ | ✅ | ❌ | ❌ |
| Binaries | ✅ | ✅ | ❌ | ❌ |

---

## Watch Mode

During development, watch the manifest and rebuild automatically:

```bash
xpkit watch my-plugin.yaml -o out/ -v
```

---

## GitHub Pages

This repo includes a landing page in `docs/index.html`. Enable GitHub Pages from repo settings → Pages → Source: Deploy from a branch → `/docs` folder.

---

## License

MIT
