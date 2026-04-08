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

# ---- File Lock (防止重复执行, 兼容 macOS/Linux) ----
LOCKDIR="$WORK_DIR/.patrol.lock"
cleanup_lock() { rmdir "$LOCKDIR" 2>/dev/null || true; }
trap cleanup_lock EXIT

if ! mkdir "$LOCKDIR" 2>/dev/null; then
  echo "[patrol] Another patrol instance is running in $WORK_DIR, exiting."
  exit 0
fi

TS=$(date +%s)

# ---- Deploy config to work-dir (插件交付物 copy 到运行时目录) ----
cp "$HARNESS_DIR/config/orchestration-claude.md" "$WORK_DIR/CLAUDE.md"

# ---- Phase 1: Orchestration ----
ORCH_SKILL="$HARNESS_DIR/skills/orchestration/SKILL.md"
ORCH_LOG="$WORK_DIR/logs/orchestration-$TS.log"

echo "[patrol] Phase 1: Orchestration ($(date -u +%Y-%m-%dT%H:%M:%SZ))"

# Orchestration 在隔离的 work-dir 中运行，CLAUDE.md 已 copy 到位
(cd "$WORK_DIR" && claude -p "$(cat "$ORCH_SKILL")

repo: $REPO
project_dir: $PROJECT_DIR
work_dir: $WORK_DIR" \
  --model opus \
  --output-format stream-json \
  ) | tee "$ORCH_LOG"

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
      (cd "$PROJECT_DIR" && claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE" \
        --model "$MODEL" \
        --output-format stream-json \
        ) | tee "$LOG" || echo "[patrol] WARNING: planner exited non-zero for #$ISSUE"
      ;;

    generator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      if [[ ! -d "$WT_DIR" ]]; then
        git -C "$PROJECT_DIR" worktree add "$WT_DIR" "$BRANCH" 2>/dev/null \
          || git -C "$PROJECT_DIR" worktree add -b "$BRANCH" "$WT_DIR"
      fi
      (cd "$WT_DIR" && claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: ${CHILD:-$ISSUE}" \
        --model "$MODEL" \
        --output-format stream-json \
        ) | tee "$LOG" || echo "[patrol] WARNING: generator exited non-zero for #${CHILD:-$ISSUE}"
      ;;

    evaluator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      CWD="${WT_DIR:-$PROJECT_DIR}"
      [[ ! -d "$CWD" ]] && CWD="$PROJECT_DIR"
      (cd "$CWD" && claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE
branch: $BRANCH" \
        --model "$MODEL" \
        --output-format stream-json \
        ) | tee "$LOG" || echo "[patrol] WARNING: evaluator exited non-zero for #$ISSUE"
      ;;

    *)
      echo "[patrol] ERROR: Unknown skill: $SKILL"
      ;;
  esac
done

# ---- Cleanup ----
mv "$QUEUE" "$WORK_DIR/archive/queue-$TS.json"
echo "[patrol] Round $TS complete ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
