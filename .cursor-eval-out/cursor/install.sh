#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Copy to .cursor/
DEST="${PWD}/.cursor"
mkdir -p "${DEST}"
cp -R "${DIR}"/rules "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/commands "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/skills "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/agents "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/hooks.json "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/mcp.json "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/lsp.json "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/settings.json "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/bin "${DEST}"/ 2>/dev/null || true
mkdir -p "${DEST}"/.cursor-plugin
cp "${DIR}"/.cursor-plugin/plugin.json "${DEST}"/.cursor-plugin/
echo "✅ Cursor plugin installed to ${DEST}"
