#!/usr/bin/env bash
# Install Sandhata skills for Claude, OpenAI Codex, Cursor and GitHub Copilot.
#
# Usage:
#   scripts/install.sh --tool <claude|codex|cursor|copilot|all> --scope <user|project|custom>
#                      [--target <dir>] [--skill <name>]... [--copy|--link] [--dry-run]
#                      [--mandatory] [--no-agents] [--force] [--hooks]
#
#   --scope user     install into your home directory (default: symlinks, so `git pull` updates)
#   --scope project  install into a repo given by --target (default: copies, so you can commit them)
#   --scope custom   install into exactly the directory given by --target
#   --skill NAME     install only this skill (repeatable); default is all skills
#   --mandatory      install only the mandatory skills (adoption: mandatory; needs python3); add --skill for your stack
#   --no-agents      skip the model-policy agents (sandhata-reviewer, -planner, -implementer)
#   --hooks          also install the recommended hooks (project scope only; docs/hooks.md)
#   --force          replace installed agent files even if you edited them (drops a customised `model:`)
#
# Agents (docs/model-policy.md): claude/all -> .claude/agents; copilot/all -> .github/agents (project)
# or ~/.copilot/agents (user). Copilot agents are always copied so you can set `model:` locally.
# Agents are not installed with --scope custom.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_SRC="$REPO_ROOT/skills"

TOOL=""; SCOPE=""; TARGET=""; MODE=""; DRY_RUN=0; AGENTS=1; FORCE=0; HOOKS=0; MANDATORY=0; SKILLS=()

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit "${1:-1}"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tool)    TOOL="${2:-}"; shift 2 ;;
    --scope)   SCOPE="${2:-}"; shift 2 ;;
    --target)  TARGET="${2:-}"; shift 2 ;;
    --skill)   SKILLS+=("${2:-}"); shift 2 ;;
    --copy)    MODE="copy"; shift ;;
    --link)    MODE="link"; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --no-agents) AGENTS=0; shift ;;
    --force)   FORCE=1; shift ;;
    --hooks)   HOOKS=1; shift ;;
    --mandatory) MANDATORY=1; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -n "$TOOL" && -n "$SCOPE" ]] || usage
case "$TOOL" in
  claude|codex|cursor|copilot|all) ;;
  *) echo "Invalid --tool: $TOOL" >&2; usage ;;
esac
case "$SCOPE" in
  user) MODE="${MODE:-link}" ;;
  project|custom)
    [[ -n "$TARGET" ]] || { echo "--target is required for --scope $SCOPE" >&2; exit 1; }
    [[ -d "$TARGET" || "$SCOPE" == custom ]] || { echo "Target directory not found: $TARGET" >&2; exit 1; }
    MODE="${MODE:-copy}" ;;
  *) echo "Invalid --scope: $SCOPE" >&2; usage ;;
esac

if [[ $HOOKS -eq 1 && "$SCOPE" != project ]]; then
  echo "--hooks needs --scope project: hooks are installed per repository" >&2; exit 1
fi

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

if [[ $MANDATORY -eq 1 ]]; then
  # Mandatory skills (read with the validator's frontmatter parser) plus any --skill given.
  mandatory_list="$(python3 "$REPO_ROOT/scripts/validate_skills.py" --list-adoption mandatory "$SKILLS_SRC")" \
    || { echo "Could not list the mandatory skills (--mandatory needs python3 3.9+)" >&2; exit 1; }
  while IFS= read -r name; do
    [[ -n "$name" ]] || continue
    dup=0
    for s in ${SKILLS[@]+"${SKILLS[@]}"}; do [[ "$s" == "$name" ]] && dup=1; done
    [[ $dup -eq 1 ]] || SKILLS+=("$name")
  done <<< "$mandatory_list"
  if [[ $AGENTS -eq 0 ]]; then
    echo "  note: --no-agents skips the sandhata-planner agent (planning and design still install as skills)" >&2
  fi
elif [[ ${#SKILLS[@]} -eq 0 ]]; then
  for d in "$SKILLS_SRC"/*/; do SKILLS+=("$(basename "$d")"); done
fi

[[ ${#SKILLS[@]} -gt 0 ]] || { echo "No skills selected" >&2; exit 1; }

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

# Model-policy agents: each pins a model tier (advanced reviewer/planner, standard implementer).
# Agents are tracked in <dest>/.sandhata-agents.sha256, one tab-separated line per file:
#   <hash of the file without its model: line> TAB <name> TAB <model: line shipped by this repo>
# On re-run, a copied agent whose body is unchanged since install is upgraded. Its `model:` line
# follows the repo unless you changed it from what the repo shipped, in which case yours is kept.
# A body you edited, or a file with no record, is kept with a warning; --force replaces it.
AGENT_MANIFEST=".sandhata-agents.sha256"
TAB=$'\t'
sha() { if command -v sha256sum >/dev/null; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi; }
body_hash() { { grep -v '^model:' "$1" || true; } | sha; }
model_line() { grep -m1 '^model:' "$1" || true; }
install_agents() {  # $1 = source dir, $2 = destination dir, $3 = link|copy
  local manifest="$2/$AGENT_MANIFEST" new_manifest="" f name out rec rec_body rec_model user_model
  run mkdir -p "$2"
  for f in "$1"/*.md; do
    name="$(basename "$f")"; out="$2/$name"; user_model=""
    if [[ -f "$out" && ! -L "$out" && $FORCE -eq 0 ]] && ! cmp -s "$f" "$out"; then
      rec=""; [[ -f "$manifest" ]] && rec="$(awk -F'\t' -v n="$name" '$2 == n' "$manifest")"
      rec_body="${rec%%${TAB}*}"; rec_model="${rec##*${TAB}}"
      if [[ -z "$rec" || "$(body_hash "$out")" != "$rec_body" ]]; then
        echo "  skip  agent $name: $out has local edits beyond \`model:\`; kept it (re-run with --force to replace)"
        [[ -n "$rec" ]] && new_manifest+="$rec"$'\n'
        continue
      fi
      # Body untouched. Keep the model line only if you changed it from what the repo shipped.
      if [[ "$(model_line "$out")" != "$rec_model" && "$(model_line "$out")" != "$(model_line "$f")" ]]; then
        user_model="$(model_line "$out")"
      fi
    fi
    if [[ -L "$out" || -e "$out" ]]; then run rm -f "$out"; fi
    if [[ "$3" == link ]]; then
      run ln -s "$f" "$out"
    elif [[ -n "$user_model" ]]; then
      if [[ $DRY_RUN -eq 1 ]]; then echo "[dry-run] cp $f $out (keeping $user_model)"
      else M="$user_model" awk '/^model:/ && !done {print ENVIRON["M"]; done=1; next} {print}' "$f" > "$out"; fi
    else
      run cp "$f" "$out"
    fi
    echo "  $3  agent $name -> $out${user_model:+ (kept your $user_model)}"
    if [[ "$3" == copy ]]; then
      new_manifest+="$(body_hash "$f")${TAB}${name}${TAB}$(model_line "$f")"$'\n'
    fi
  done
  if [[ "$3" == copy && $DRY_RUN -eq 0 ]]; then printf '%s' "$new_manifest" > "$manifest"; fi
}
if [[ $AGENTS -eq 1 && "$SCOPE" == custom ]]; then
  echo "  note: agents are not installed with --scope custom; re-run with --scope user or project"
elif [[ $AGENTS -eq 1 ]]; then
  if [[ "$SCOPE" == user ]]; then base="$HOME"; else base="$(cd "$TARGET" && pwd)"; fi
  case "$TOOL" in
    claude|all) install_agents "$REPO_ROOT/agents" "$base/.claude/agents" "$MODE" ;;
  esac
  case "$TOOL" in
    copilot|all)
      if [[ "$SCOPE" == project ]]; then dir="$base/.github/agents"; else dir="$base/.copilot/agents"; fi
      install_agents "$REPO_ROOT/configs/copilot/agents" "$dir" copy ;;
  esac
  case "$TOOL" in
    codex|all) echo "  note: for Codex model tiers, copy configs/codex/*.config.toml to ~/.codex/ (see docs/model-policy.md)" ;;
  esac
fi

if [[ $HOOKS -eq 1 ]]; then
  dry=(); [[ $DRY_RUN -eq 1 ]] && dry=(--dry-run)
  python3 "$REPO_ROOT/scripts/install_hooks.py" --target "$TARGET" --tool "$TOOL" ${dry[@]+"${dry[@]}"} | sed 's/^/  /'
fi

echo "Done. Restart or reload your AI tool to pick up the skills."
