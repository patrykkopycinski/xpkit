#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Copy skills to ~/.hermes/skills/
PLUGIN_NAME=$(basename "${DIR}")
DEST="${HOME}/.hermes/skills"
mkdir -p "${DEST}"
cp -R "${DIR}"/skills/* "${DEST}"/ 2>/dev/null || true
echo "✅ Hermes skills installed to ${DEST}"
