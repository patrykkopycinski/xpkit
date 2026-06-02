---
name: threat-hunting
description: 'Hunt for threats in Elasticsearch using behavioral indicators, anomaly
  detection, and Osquery. Use when the user wants to proactively search for compromise
  or suspicious behavior.

  '
---

# Threat Hunting

Proactively hunt for threats in Elasticsearch data.

## Techniques
- **Behavioral**: Search for unusual `process.parent.name`, `dll.path`, or `registry.path` patterns.
- **Osquery**: Use live queries to inspect running processes, open network connections, and file integrity.
- **Anomalies**: Leverage ML jobs for rare process execution and unusual login locations.
- **MITRE**: Map findings to ATT&CK tactics and generate detection rule candidates.

