---
name: detection-rule-review
description: 'Review and validate Elastic Security detection rules against MITRE ATT&CK
  mapping, syntax correctness, and performance. Use when the user is authoring or
  editing detection rules.

  '
---

# Detection Rule Review

Validate detection rules for the Elastic Security detection engine.

## Checks
1. **MITRE Mapping**: Ensure `threat` array includes tactic and technique references.
2. **Syntax**: Validate KQL, EQL, or ES|QL query syntax against the rule schema.
3. **Performance**: Flag rules without `query` filters that may scan excessive data.
4. **Metadata**: Check that `name`, `description`, `severity`, `risk_score` are present.
5. **False-positive guidance**: Ensure `false_positives` array has at least one entry with guidance.

