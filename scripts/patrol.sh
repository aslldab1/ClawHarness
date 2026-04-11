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
PIDFILE="$LOCKDIR/pid"
cleanup_lock() { rm -f "$PIDFILE"; rmdir "$LOCKDIR" 2>/dev/null || true; }
trap cleanup_lock EXIT

if ! mkdir "$LOCKDIR" 2>/dev/null; then
  # Lock 存在 — 检查持有者是否还活着
  if [[ -f "$PIDFILE" ]]; then
    OLD_PID=$(cat "$PIDFILE" 2>/dev/null)
    if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
      echo "[patrol] Another patrol instance (PID $OLD_PID) is running in $WORK_DIR, exiting."
      exit 0
    else
      echo "[patrol] Stale lock found (PID $OLD_PID is dead), reclaiming."
      rm -f "$PIDFILE"
      rmdir "$LOCKDIR" 2>/dev/null || true
      mkdir "$LOCKDIR" 2>/dev/null || { echo "[patrol] Failed to reclaim lock"; exit 1; }
    fi
  else
    # Lock 目录存在但没有 PID 文件 — 视为残留
    echo "[patrol] Stale lock found (no PID file), reclaiming."
    rmdir "$LOCKDIR" 2>/dev/null || rm -rf "$LOCKDIR"
    mkdir "$LOCKDIR" 2>/dev/null || { echo "[patrol] Failed to reclaim lock"; exit 1; }
  fi
fi
echo $$ > "$PIDFILE"

TS=$(date +%s)

# ---- Helper: strip YAML frontmatter from skill files ----
strip_frontmatter() {
  awk 'BEGIN{fm=0} /^---$/{fm++; next} fm>=2||fm==0{print}' "$1"
}

# ---- Helper: ensure a worktree exists at $1 checked out on branch $2 ----
# If the worktree exists but is on a different branch, remove and recreate.
ensure_worktree() {
  local wt_dir="$1"
  local want_branch="$2"
  if [[ -d "$wt_dir" ]]; then
    local cur_branch
    cur_branch=$(git -C "$wt_dir" branch --show-current 2>/dev/null || echo "")
    if [[ "$cur_branch" == "$want_branch" ]]; then
      return 0
    fi
    echo "[patrol] Worktree $wt_dir on branch '$cur_branch' != '$want_branch', recreating"
    git -C "$PROJECT_DIR" worktree remove "$wt_dir" --force 2>/dev/null \
      || rm -rf "$wt_dir"
  fi
  git -C "$PROJECT_DIR" worktree add "$wt_dir" "$want_branch" 2>/dev/null \
    || git -C "$PROJECT_DIR" worktree add -b "$want_branch" "$wt_dir"
}

# ---- Deploy config to work-dir (插件交付物 copy 到运行时目录) ----
cp "$HARNESS_DIR/config/orchestration-claude.md" "$WORK_DIR/CLAUDE.md"

# ---- Phase 0: Hard timeout sweep (S2) ----
# Shell-level guard: any issue stuck in planning/implementing/validating for
# > 30 min gets force-reset to harness:new. This is a hard fallback regardless
# of whether the orchestration LLM remembers to fix stale state.
#
# ISS-010 fix: Also check child issue updatedAt — if any child was updated
# recently, the parent is not truly stuck (just waiting for orchestration
# to catch up after a patrol gap).
echo "[patrol] Phase 0: Hard timeout sweep ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
TIMEOUT_THRESHOLD=$(python3 -c "
from datetime import datetime, timedelta, timezone
print((datetime.now(timezone.utc) - timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M:%SZ'))
")
for STUCK_LABEL in harness:planning harness:implementing harness:validating; do
  STUCK_NUMBERS=$(gh issue list --repo "$REPO" \
      --label "$STUCK_LABEL" --state open \
      --json number,updatedAt \
      --jq ".[] | select(.updatedAt < \"$TIMEOUT_THRESHOLD\") | .number" 2>/dev/null || true)
  for ISSUE_NUM in $STUCK_NUMBERS; do
    # Check if any child issue was updated recently (ISS-010)
    CHILD_RECENT=$(gh issue list --repo "$REPO" --state all \
        --search "parent: #$ISSUE_NUM in:body" \
        --json number,updatedAt \
        --jq "[.[] | select(.updatedAt >= \"$TIMEOUT_THRESHOLD\")] | length" 2>/dev/null || echo "0")
    if [[ "$CHILD_RECENT" -gt 0 ]]; then
      echo "[patrol] Issue #$ISSUE_NUM has recently-updated children, skipping timeout reset"
      continue
    fi
    echo "[patrol] Issue #$ISSUE_NUM stuck in $STUCK_LABEL > 30min, force-reset to harness:new"
    gh issue edit "$ISSUE_NUM" --repo "$REPO" \
      --remove-label "$STUCK_LABEL" \
      --add-label "harness:new" 2>/dev/null || true
    gh issue comment "$ISSUE_NUM" --repo "$REPO" \
      --body "⏱️ patrol.sh hard-timeout: $STUCK_LABEL 超过 30 分钟未更新，强制回退到 harness:new ($(date -u +%Y-%m-%dT%H:%M:%SZ))" 2>/dev/null || true
  done
done

# ---- Phase 1: Orchestration (Python engine or LLM fallback) ----
HARNESS_USE_PYTHON_ORCH="${HARNESS_USE_PYTHON_ORCH:-1}"
ORCH_LOG="$WORK_DIR/logs/orchestration-$TS.log"
QUEUE="$WORK_DIR/dispatch-queue.json"

echo "[patrol] Phase 1: Orchestration ($(date -u +%Y-%m-%dT%H:%M:%SZ)) [python=$HARNESS_USE_PYTHON_ORCH]"

if [[ "$HARNESS_USE_PYTHON_ORCH" == "1" ]]; then
  # v2: Python deterministic orchestrator
  echo "[patrol] orchestration log -> $ORCH_LOG (tail -f to follow)"
  HARNESS_REPO="$REPO" HARNESS_WORK_DIR="$WORK_DIR" HARNESS_DIR="$HARNESS_DIR" \
    python3 -m engine.orchestrator > "$ORCH_LOG" 2>&1 \
    || echo "[patrol] WARNING: python orchestrator exited non-zero"
else
  # v1 fallback: LLM-based orchestration
  ORCH_SKILL="$HARNESS_DIR/skills/orchestration/SKILL.md"
  echo "[patrol] orchestration log -> $ORCH_LOG (tail -f to follow)"
  (cd "$WORK_DIR" && claude -p --dangerously-skip-permissions "$(strip_frontmatter "$ORCH_SKILL")

repo: $REPO
project_dir: $PROJECT_DIR
work_dir: $WORK_DIR" \
    --model opus \
    --verbose --output-format stream-json \
    ) > "$ORCH_LOG" 2>&1 || echo "[patrol] WARNING: orchestration exited non-zero"
fi

# Phase 1.5 removed — validating force-inject logic is now built into
# YAML state rules (validating.yaml: evaluator_pending rule).

if [[ ! -f "$QUEUE" ]] || [[ "$(jq length "$QUEUE" 2>/dev/null)" == "0" ]]; then
  echo "[patrol] No tasks to dispatch"
  exit 0
fi

echo "[patrol] Phase 2: Dispatching $(jq length "$QUEUE") tasks"

# ---- Helper: retry wrapper for claude -p (O-3) ----
run_with_retry() {
  local label="$1"; shift
  "$@" && return 0
  echo "[patrol] WARNING: $label failed, retrying in 30s..."
  sleep 30
  "$@" && return 0
  echo "[patrol] WARNING: $label failed after retry"
  return 1
}

# ---- Phase 2: Dispatch ----
jq -c '.[]' "$QUEUE" | while read -r entry; do
  SKILL=$(echo "$entry" | jq -r '.skill')
  ISSUE=$(echo "$entry" | jq -r '.issue')
  MODEL=$(echo "$entry" | jq -r '.model // "sonnet"')
  CHILD=$(echo "$entry" | jq -r '.child_issue // empty')
  BRANCH=$(echo "$entry" | jq -r '.branch // empty')
  HUMAN_FEEDBACK=$(echo "$entry" | jq -r '.human_feedback // empty')
  # 单分支模式：所有子 issue 共用父 issue 的分支
  # Fallback: branch 名基于父 issue（而非子 issue）
  [[ -z "$BRANCH" ]] && BRANCH="harness/issue-${ISSUE}"
  # Fallback: child_issue 缺失时用 issue
  [[ -z "$CHILD" ]] && CHILD="$ISSUE"
  SKILL_FILE="$HARNESS_DIR/skills/$SKILL/SKILL.md"
  LOG="$WORK_DIR/logs/$SKILL-${CHILD:-$ISSUE}-$TS.log"

  if [[ ! -f "$SKILL_FILE" ]]; then
    echo "[patrol] ERROR: Skill file not found: $SKILL_FILE"
    continue
  fi

  echo "[patrol] Dispatching $SKILL for issue #${CHILD:-$ISSUE} (model: $MODEL)"

  case $SKILL in
    planner)
      PLANNER_PROMPT="$(strip_frontmatter "$SKILL_FILE")

repo: $REPO
issue: $ISSUE"
      [[ -n "$HUMAN_FEEDBACK" ]] && PLANNER_PROMPT="$PLANNER_PROMPT
human_feedback: $HUMAN_FEEDBACK"

      echo "[patrol] planner log -> $LOG (tail -f to follow)"
      run_with_retry "planner #$ISSUE" \
        sh -c "cd \"$PROJECT_DIR\" && claude -p --dangerously-skip-permissions \"\$1\" \
          --model \"$MODEL\" \
          --verbose --output-format stream-json" -- "$PLANNER_PROMPT" \
        > "$LOG" 2>&1 || echo "[patrol] WARNING: planner exited non-zero for #$ISSUE"
      ;;

    generator)
      # 单分支模式：worktree 以父 issue 命名，所有子 issue 共用
      WT_DIR="$WORK_DIR/worktrees/issue-${ISSUE}"
      ensure_worktree "$WT_DIR" "$BRANCH"
      GENERATOR_PROMPT="$(strip_frontmatter "$SKILL_FILE")

repo: $REPO
issue: ${CHILD:-$ISSUE}"
      [[ -n "$HUMAN_FEEDBACK" ]] && GENERATOR_PROMPT="$GENERATOR_PROMPT
human_feedback: $HUMAN_FEEDBACK"

      # S-5: 父 issue 上下文注入（PRP 自包含的安全网）
      PARENT_NUM=$(gh issue view "${CHILD:-$ISSUE}" --repo "$REPO" --json body \
        --jq '.body' 2>/dev/null | grep -oE 'parent: #[0-9]+' | grep -oE '[0-9]+' || true)
      if [[ -n "$PARENT_NUM" ]]; then
        PARENT_CONTEXT=$(gh issue view "$PARENT_NUM" --repo "$REPO" --json title,body \
          --jq '"## 父 issue 上下文\n标题: " + .title + "\n" + .body' 2>/dev/null \
          | head -100 || true)
        [[ -n "$PARENT_CONTEXT" ]] && GENERATOR_PROMPT="$GENERATOR_PROMPT

$PARENT_CONTEXT"
      fi

      echo "[patrol] generator log -> $LOG (tail -f to follow)"
      run_with_retry "generator #${CHILD:-$ISSUE}" \
        sh -c "cd \"$WT_DIR\" && claude -p --dangerously-skip-permissions \"\$1\" \
          --model \"$MODEL\" \
          --verbose --output-format stream-json" -- "$GENERATOR_PROMPT" \
        > "$LOG" 2>&1 || echo "[patrol] WARNING: generator exited non-zero for #${CHILD:-$ISSUE}"
      ;;

    evaluator)
      # evaluator 在父 issue 的 worktree 中运行
      WT_DIR="$WORK_DIR/worktrees/issue-${ISSUE}"
      ensure_worktree "$WT_DIR" "$BRANCH"
      CWD="$WT_DIR"
      [[ ! -d "$CWD" ]] && CWD="$PROJECT_DIR"
      EVALUATOR_PROMPT="$(strip_frontmatter "$SKILL_FILE")

repo: $REPO
issue: $ISSUE
branch: $BRANCH
harness_dir: $HARNESS_DIR"
      echo "[patrol] evaluator log -> $LOG (tail -f to follow)"
      run_with_retry "evaluator #$ISSUE" \
        sh -c "cd \"$CWD\" && claude -p --dangerously-skip-permissions \"\$1\" \
          --model \"$MODEL\" \
          --verbose --output-format stream-json" -- "$EVALUATOR_PROMPT" \
        > "$LOG" 2>&1 || echo "[patrol] WARNING: evaluator exited non-zero for #$ISSUE"
      ;;

    *)
      echo "[patrol] ERROR: Unknown skill: $SKILL"
      ;;
  esac
done

# ---- Cleanup & Summary Archive (O-4) ----
mv "$QUEUE" "$WORK_DIR/archive/queue-$TS.json"

# Generate round summary and append to progress.log
ROUND_END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
DISPATCHED_COUNT=$(jq length "$WORK_DIR/archive/queue-$TS.json" 2>/dev/null || echo "0")
cat >> "$WORK_DIR/progress.log" <<EOF

--- round: $TS
timestamp: $ROUND_END
dispatched_count: $DISPATCHED_COUNT
queue_file: archive/queue-$TS.json
---
EOF

echo "[patrol] Round $TS complete ($ROUND_END)"
