#!/usr/bin/env bash
# Install Sandhata skills for Claude, OpenAI Codex, Cursor and GitHub Copilot.
#
# Usage:
#   scripts/install.sh --tool <claude|codex|cursor|copilot|all> --scope <user|project|custom>
#                      [--target <dir>] [--skill <name>]... [--copy|--link] [--dry-run]
#
#   --scope user     install into your home directory (default: symlinks, so `git pull` updates)
#   --scope project  install into a repo given by --target (default: copies, so you can commit them)
#   --scope custom   install into exactly the directory given by --target
#   --skill NAME     install only this skill (repeatable); default is all skills
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_SRC="$REPO_ROOT/skills"

TOOL=""; SCOPE=""; TARGET=""; MODE=""; DRY_RUN=0; SKILLS=()

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-1}"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tool)    TOOL="${2:-}"; shift 2 ;;
    --scope)   SCOPE="${2:-}"; shift 2 ;;
    --target)  TARGET="${2:-}"; shift 2 ;;
    --skill)   SKILLS+=("${2:-}"); shift 2 ;;
    --copy)    MODE="copy"; shift ;;
    --link)    MODE="link"; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -n "$TOOL" && -n "$SCOPE" ]] || usage
case "$SCOPE" in
  user) MODE="${MODE:-link}" ;;
  project|custom)
    [[ -n "$TARGET" ]] || { echo "--target is required for --scope $SCOPE" >&2; exit 1; }
    [[ -d "$TARGET" || "$SCOPE" == custom ]] || { echo "Target directory not found: $TARGET" >&2; exit 1; }
    MODE="${MODE:-copy}" ;;
  *) echo "Invalid --scope: $SCOPE" >&2; usage ;;
esac

# Destination folder(s) for a tool and scope.
dests_for() {
  local tool="$1"
  if [[ "$SCOPE" == custom ]]; then echo "$TARGET"; return; fi
  local base; if [[ "$SCOPE" == user ]]; then base="$HOME"; else base="$(cd "$TARGET" && pwd)"; fi
  case "$tool" in
    claude)  echo "$base/.claude/skills" ;;
    codex)   echo "$base/.agents/skills" ;;
    cursor)  echo "$base/.cursor/skills" ;;
    copilot) if [[ "$SCOPE" == user ]]; then echo "$base/.copilot/skills"; else echo "$base/.github/skills"; fi ;;
    # .claude/skills is read by Claude, Cursor and Copilot; .agents/skills by Codex and Copilot.
    all)     echo "$base/.claude/skills"; echo "$base/.agents/skills" ;;
    *) echo "Invalid --tool: $tool" >&2; exit 1 ;;
  esac
}

if [[ ${#SKILLS[@]} -eq 0 ]]; then
  for d in "$SKILLS_SRC"/*/; do SKILLS+=("$(basename "$d")"); done
fi

run() { if [[ $DRY_RUN -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi; }

while IFS= read -r dest; do
  run mkdir -p "$dest"
  for skill in "${SKILLS[@]}"; do
    src="$SKILLS_SRC/$skill"
    [[ -f "$src/SKILL.md" ]] || { echo "No such skill: $skill" >&2; exit 1; }
    out="$dest/$skill"
    if [[ -L "$out" || -e "$out" ]]; then run rm -rf "$out"; fi
    if [[ "$MODE" == link ]]; then run ln -s "$src" "$out"; else run cp -R "$src" "$out"; fi
    echo "  $MODE  $skill -> $out"
  done
done < <(dests_for "$TOOL")

echo "Done. Restart or reload your AI tool to pick up the skills."
