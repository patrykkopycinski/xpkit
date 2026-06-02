---
name: alert-investigation
description: 'Investigate Elastic Security alerts by querying alert documents, pivoting
  to source events, and suggesting response actions. Use when the user mentions alerts,
  detections, or suspicious activity.

  '
---

# Alert Investigation

Investigate alerts from the Elastic Security detection engine.

## Workflow
1. Query `.alerts-security*` indices for the alert ID or signal name.
2. Extract `kibana.alert.rule.name`, `kibana.alert.reason`, and `process.*` fields.
3. Pivot to source indices using `process.entity_id` or `host.name`.
4. timeline: sort by `@timestamp` to reconstruct the attack chain.
5. Recommend response: isolate host, disable user, or create case.

