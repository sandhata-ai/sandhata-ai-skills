#!/usr/bin/env bash
# Zip each skill into dist/<skill>.zip for upload to Claude.ai or ChatGPT.
# Usage: scripts/package_skills.sh [skill-name ...]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$REPO_ROOT/dist"
mkdir -p "$DIST"

if [[ $# -eq 0 ]]; then
  set -- $(cd "$REPO_ROOT/skills" && ls -d */ | tr -d /)
fi

for skill in "$@"; do
  [[ -f "$REPO_ROOT/skills/$skill/SKILL.md" ]] || { echo "No such skill: $skill" >&2; exit 1; }
  rm -f "$DIST/$skill.zip"
  (cd "$REPO_ROOT/skills" && zip -qr "$DIST/$skill.zip" "$skill" -x '*.DS_Store' '*/__pycache__/*')
  echo "  packaged $DIST/$skill.zip"
done
