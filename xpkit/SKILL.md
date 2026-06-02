---
name: xpkit-author
description: >
  How to author, maintain, and evaluate xpkit plugin manifests that transpile
  to Cursor, Claude Code, Hermes, and pi.
metadata:
  category: devops
  version: 1.0.0
---

# xpkit Author Skill

You are an expert in cross-platform plugin authoring using xpkit.

## xpkit Manifest Structure

Every xpkit manifest (`xp-plugin.yaml`) starts with:

```yaml
name: my-plugin
description: What this plugin does
version: "1.0.0"
author: Your Name
```

Then add components under these top-level keys:

| Key | Purpose | Transpiled to |
|-----|---------|---------------|
| `skills` | Task-specific knowledge + instructions | `.cursor/skills/`, `.claude/skills/`, `~/.hermes/skills/`, `pi/src/extensions/` |
| `rules` | Always-on behavior constraints | `.cursor/rules/*.mdc`, `.claude/output-styles/` |
| `commands` | Slash commands | `.cursor/commands/`, `.claude/commands/`, `pi` registered commands |
| `agents` | Subagent definitions | `.cursor/agents/`, `.claude/agents/` |
| `hooks` | Lifecycle scripts | `hooks.json` → Cursor/Claude |
| `mcp_servers` | External tool adapters | `.cursor/mcp.json`, `.claude/mcp.json` |
| `output_styles` | Tone/format modifiers | `.claude/output-styles/` |
| `lsp_servers` | Language servers | `.cursor/lsp.json`, `.claude/lsp.json` |
| `monitors` | Background checks | `.claude/monitors.json` |
| `themes` | UI color overrides | `.claude/themes/` |
| `settings` | Agent default settings | `.claude/settings.json` |
| `bin` | Executable scripts | `bin/` |
| `pi` | pi-coding-agent extensions | `src/extensions/*.mjs` |
| `evals` | Test definitions | Eval harness |

## xpkit CLI Commands

| Command | Purpose |
|---------|---------|
| `xpkit transpile [manifest] -o out/` | Generate native artifacts |
| `xpkit watch [manifest] -o out/` | Auto-rebuild on change |
| `xpkit init [name] -o path.yaml` | Scaffold a starter manifest |
| `xpkit validate [manifest]` | Check manifest validity |
| `xpkit import [dir] -o manifest.yaml` | Import existing plugin into xpkit |
| `xpkit diff [manifest] -o out/` | Preview changes |
| `xpkit clean -o out/` | Remove output directory |
| `xpkit eval [manifest] --format md` | Run eval tests |
| `xpkit report eval.json -o report.html` | Generate HTML report |
| `xpkit doctor` | Check system readiness |

## Eval Section

Add evals to your manifest to test skill behavior:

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
- `contains` — response must contain all keywords
- `not_contains` — response must NOT contain forbidden words
- `regex` — response must match regex pattern
- `llm_judge` — another LLM scores against criteria (0-1)
- `length` — response length must be within bounds

## Best Practices

1. **Use env vars** for secrets: `{{env.ES_PASSWORD}}`
2. **Keep skills focused** — one task per skill, <500 lines
3. **Add evals** — every skill should have at least one eval test
4. **Version everything** — use semantic versioning
5. **Lint before commit** — `xpkit validate && xpkit eval`
6. **Import brownfield** — use `xpkit import` to convert existing plugins
7. **Run doctor** — `xpkit doctor` checks harness readiness

## Per-Harness Gotchas

| Harness | Common Issue | Fix |
|---------|-------------|-----|
| **Cursor** | Plugin JSON invalid | Ensure `version` is a string |
| **Claude** | Output styles not loading | Place in `~/.claude/skills/<name>/output-styles/` |
| **Hermes** | Skill not visible | Category dir must exist: `~/.hermes/skills/<category>/<name>/` |
| **pi** | Extension not loading | Must be imported by `scripts/launch.mjs` |

## Troubleshooting

- **"Manifest is invalid"** → Check `xpkit validate` output for missing required fields
- **"Skill not found"** → Verify skill name matches `target` in eval tests
- **"LLM call failed"** → Set `OPENAI_API_KEY` or install `litellm`
- **"Node check failed"** → Install Node.js; required for pi extension validation
