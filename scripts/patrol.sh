#!/usr/bin/env bash
set -euo pipefail

# ---- Arguments ----
REPO=""
PROJECT_DIR=""
WORK_DIR=""
HARNESS_DIR="$(cd "$(dirname "$0")/.." && pwd)"

while [[ $# -gt 0 ]]; do
  case $1 in
    --repo)        REPO="$2"; shift 2 ;;
    --project-dir) PROJECT_DIR="$2"; shift 2 ;;
    --work-dir)    WORK_DIR="$2"; shift 2 ;;
    *)             echo "Unknown arg: $1"; exit 1 ;;
  esac
done

[[ -z "$REPO" || -z "$PROJECT_DIR" || -z "$WORK_DIR" ]] && \
  { echo "Usage: patrol.sh --repo OWNER/REPO --project-dir DIR --work-dir DIR"; exit 1; }

mkdir -p "$WORK_DIR/logs" "$WORK_DIR/archive" "$WORK_DIR/worktrees"

# ---- File Lock (防止重复执行) ----
LOCKFILE="$WORK_DIR/.patrol.lock"
exec 200>"$LOCKFILE"
if ! flock -n 200; then
  echo "[patrol] Another patrol instance is running in $WORK_DIR, exiting."
  exit 0
fi

TS=$(date +%s)

# ---- Phase 1: Orchestration ----
ORCH_SKILL="$HARNESS_DIR/skills/orchestration/SKILL.md"
ORCH_LOG="$WORK_DIR/logs/orchestration-$TS.log"

echo "[patrol] Phase 1: Orchestration ($(date -u +%Y-%m-%dT%H:%M:%SZ))"

claude -p "$(cat "$ORCH_SKILL")

repo: $REPO
project_dir: $PROJECT_DIR
work_dir: $WORK_DIR" \
  --model opus \
  --output-format stream-json \
  | tee "$ORCH_LOG"

QUEUE="$WORK_DIR/dispatch-queue.json"
if [[ ! -f "$QUEUE" ]] || [[ "$(jq length "$QUEUE" 2>/dev/null)" == "0" ]]; then
  echo "[patrol] No tasks to dispatch"
  exit 0
fi

echo "[patrol] Phase 2: Dispatching $(jq length "$QUEUE") tasks"

# ---- Phase 2: Dispatch ----
jq -c '.[]' "$QUEUE" | while read -r entry; do
  SKILL=$(echo "$entry" | jq -r '.skill')
  ISSUE=$(echo "$entry" | jq -r '.issue')
  MODEL=$(echo "$entry" | jq -r '.model // "sonnet"')
  CHILD=$(echo "$entry" | jq -r '.child_issue // empty')
  BRANCH=$(echo "$entry" | jq -r '.branch // empty')
  SKILL_FILE="$HARNESS_DIR/skills/$SKILL/SKILL.md"
  LOG="$WORK_DIR/logs/$SKILL-${CHILD:-$ISSUE}-$TS.log"

  if [[ ! -f "$SKILL_FILE" ]]; then
    echo "[patrol] ERROR: Skill file not found: $SKILL_FILE"
    continue
  fi

  echo "[patrol] Dispatching $SKILL for issue #${CHILD:-$ISSUE} (model: $MODEL)"

  case $SKILL in
    planner)
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE" \
        --model "$MODEL" \
        --cwd "$PROJECT_DIR" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: planner exited non-zero for #$ISSUE"
      ;;

    generator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      if [[ ! -d "$WT_DIR" ]]; then
        git -C "$PROJECT_DIR" worktree add "$WT_DIR" "$BRANCH" 2>/dev/null \
          || git -C "$PROJECT_DIR" worktree add -b "$BRANCH" "$WT_DIR"
      fi
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: ${CHILD:-$ISSUE}" \
        --model "$MODEL" \
        --cwd "$WT_DIR" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: generator exited non-zero for #${CHILD:-$ISSUE}"
      ;;

    evaluator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      CWD="${WT_DIR:-$PROJECT_DIR}"
      [[ ! -d "$CWD" ]] && CWD="$PROJECT_DIR"
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE
branch: $BRANCH" \
        --model "$MODEL" \
        --cwd "$CWD" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: evaluator exited non-zero for #$ISSUE"
      ;;

    *)
      echo "[patrol] ERROR: Unknown skill: $SKILL"
      ;;
  esac
done

# ---- Cleanup ----
mv "$QUEUE" "$WORK_DIR/archive/queue-$TS.json"
echo "[patrol] Round $TS complete ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
