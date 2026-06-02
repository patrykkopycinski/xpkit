#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Copy to pi project
DEST="${PWD}/src/extensions"
mkdir -p "${DEST}"
cp "${DIR}"/src/extensions/*.mjs "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/skills "${PWD}"/ 2>/dev/null || true
cp "${DIR}"/mcp.json "${PWD}"/ 2>/dev/null || true
echo "✅ pi extensions installed to ${DEST}"
echo "   Add extensions to your launch.mjs extensionPaths array"
