# Architecture

## Overview

ClawHarness automates the full development lifecycle from Issue to Merge. The core loop is:

```
Human creates Issue
  → OpenClaw dispatches Planner
    → Human approves Plan
      → Router assigns Coder (Claude Code or Codex)
        → Validator runs L1/L2/L3 rules
          → Human reviews PR
            → Merge & close
```

Every step is driven by Issue labels (state machine) and recorded in `progress.json` (checkpoint). OpenClaw polls every 5 minutes and advances the pipeline for any Issue whose state allows a transition.

## State Machine

```
                          ┌──────────┐
                          │   new    │
                          └────┬─────┘
                               │ dispatch planner
                          ┌────▼─────┐
                          │ planning │
                          └────┬─────┘
                               │ plan generated
                     ┌─────────▼──────────┐
                     │    plan-review      │ ← human approves
                     └─────────┬──────────┘
                               │ approved
                     ┌─────────▼──────────┐
                     │   implementing      │
                     └─────────┬──────────┘
                               │ all subtasks done
                     ┌─────────▼──────────┐
              ┌──────│    validating       │──────┐
              │      └─────────┬──────────┘      │
              │ fail (retry)   │ pass             │ fail (max attempts)
              │                │                  │
              ▼          ┌─────▼──────┐     ┌─────▼─────┐
         implementing    │human-review│     │  blocked   │
                         └─────┬──────┘     └───────────┘
                               │ approved
                          ┌────▼─────┐
                          │   done   │
                          └──────────┘
```

**States**: `new`, `planning`, `plan-review`, `implementing`, `validating`, `human-review`, `done`, `blocked`

Transitions are triggered by the Dispatcher based on the current phase in `progress.json` and the corresponding Issue label.

## Components

| Component | Module | Responsibility |
|-----------|--------|----------------|
| **Models** | `engine/models.py` | Pydantic data models: `Plan`, `Subtask`, `Progress`, `RuleDefinition`, `RuleResult`, `ValidationReport` |
| **Rule Loader** | `engine/rule_loader.py` | Discovers and parses YAML rule files from `rules/` and `.harness/rules/` |
| **Rule Executor** | `engine/rule_executor.py` | Runs individual rules by type (`command`, `grep`, `llm`) and returns `RuleResult` |
| **Validator** | `engine/validator.py` | Orchestrates rule execution across L1 → L2 → L3 layers, produces `ValidationReport` |
| **Dispatcher** | `engine/dispatcher.py` | Reads `progress.json`, determines the next action, invokes the appropriate handler |
| **Router** | `engine/router.py` | Assigns subtasks to Claude Code (high risk/complexity) or Codex (low risk/batch) |
| **Executor** | `engine/executor.py` | Wraps Claude Code and Codex CLI invocations, manages branches and commits |
| **Notifier** | `engine/notifier.py` | Formats notifications (plan ready, validation passed/failed, blocked, completed) for relay via OpenClaw |

## Validation Layers

| Layer | Name | Execution | Examples |
|-------|------|-----------|----------|
| **L1** | CI Gate | Shell commands, exit code | Lint, unit tests, coverage threshold |
| **L2** | E2E | Shell commands with assertions | Page accessibility, login flow, API smoke tests |
| **L3** | LLM Review | LLM-judged pass/fail | Security review, code quality, architecture compliance |

Rules are executed in order: L1 → L2 → L3. If any `required` rule fails in an earlier layer, subsequent layers may be skipped (fail-fast). `recommended` and `info` rules never block the pipeline.

## Fault Tolerance

| Mechanism | Purpose | Implementation |
|-----------|---------|----------------|
| **Polling** | Recover from transient failures | OpenClaw cron runs every 5 minutes; missed cycles are harmless |
| **Lock** | Prevent concurrent execution on the same Issue | `locked_by` + `locked_at` fields in `progress.json` |
| **Checkpoint** | Resume from last known state | `progress.json` records phase, subtask status, and validation rounds |
| **Heartbeat** | Detect stalled agents | `heartbeat` timestamp in `progress.json`; stale if not updated within threshold |
| **Stale Detection** | Reclaim abandoned work | Dispatcher checks `locked_at` age; releases lock if heartbeat is stale |
| **Retry** | Recover from validation failures | `attempt` counter with `max_attempts` (default 3); exceeded → `blocked` |

The guiding principle is **idempotency**: the Dispatcher can be called at any time in any state, and it will either advance the pipeline or do nothing. No action produces side effects when repeated.
