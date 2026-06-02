#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Copy to ~/.claude/skills/<name>/
PLUGIN_NAME=$(jq -r .name "${DIR}"/.claude-plugin/plugin.json)
DEST="${HOME}/.claude/skills/${PLUGIN_NAME}"
mkdir -p "${DEST}"
cp -R "${DIR}"/.claude-plugin "${DEST}"/
cp -R "${DIR}"/skills "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/commands "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/agents "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/hooks "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/output-styles "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/monitors "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/themes "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/.mcp.json "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/.lsp.json "${DEST}"/ 2>/dev/null || true
cp "${DIR}"/settings.json "${DEST}"/ 2>/dev/null || true
cp -R "${DIR}"/bin "${DEST}"/ 2>/dev/null || true
echo "✅ Claude Code plugin installed to ${DEST}"
echo "   Restart Claude Code or run: claude plugin reload"
