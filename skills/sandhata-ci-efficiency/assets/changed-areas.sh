#!/usr/bin/env bash
# Print which areas of the repo changed, as name=true|false lines for $GITHUB_OUTPUT.
#
# Usage: changed-areas.sh <base> <head>
#        changed-areas.sh --all          # everything, for example on main
#
# Fails safe: a file no rule matches, or a comparison git can't make, sets every
# area to true. Running too much costs minutes; running too little hides a bug.
set -uo pipefail

python=false
frontend=false

everything() {
  echo "changed-areas: running everything ($1)" >&2
  python=true
  frontend=true
}

if [[ "${1:-}" == "--all" ]]; then
  everything "asked to"
# --no-renames lists both the old and the new path of a moved file.
elif ! files="$(git diff --name-only --no-renames "${1:-}" "${2:-}" -- 2>/dev/null)"; then
  everything "can't compare '${1:-}' with '${2:-}'"
else
  while IFS= read -r file; do
    # ADAPT: one line per area. First match wins, and * also matches slashes.
    # Only docs/ and top-level .md files count as documentation: a .md file
    # anywhere else may be a prompt.
    case "$file" in
      "") ;;
      app/* | tests/* | requirements*.txt | pyproject.toml | ruff.toml) python=true ;;
      web/*) frontend=true ;;
      docs/* | LICENSE) ;; # nothing to test
      */*) everything "no rule for $file" ;;
      *.md) ;;
      Dockerfile | .dockerignore) ;; # docker-build.yml runs for these
      *) everything "no rule for $file" ;;
    esac
  done <<<"$files"
fi

echo "python=$python"
echo "frontend=$frontend"
