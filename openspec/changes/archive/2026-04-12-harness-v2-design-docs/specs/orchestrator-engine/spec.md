## ADDED Requirements

### Requirement: Python orchestrator replaces LLM for deterministic decisions
The system SHALL implement `engine/orchestrator.py` that reads GitHub Issue state (labels, harness:meta, sub-issues) and produces `dispatch-queue.json` using deterministic Python logic. The orchestrator SHALL handle all enumerable state transitions without LLM involvement.

#### Scenario: Normal state transition (new → planner)
- **WHEN** an issue has label `harness:new` and body contains no `- parent:` field
- **THEN** the orchestrator outputs a dispatch entry with `skill: "planner"` and `model: "opus"`

#### Scenario: Sub-issue with complete context dispatches generator directly
- **WHEN** a sub-issue has label `harness:new`, body contains `- parent:` field, and body contains `## 验收标准` and `## 任务描述` sections
- **THEN** the orchestrator changes label to `harness:implementing` and outputs a dispatch entry with `skill: "generator"`

#### Scenario: Validating issue always dispatches evaluator
- **WHEN** an issue has label `harness:validating` and `harness:meta` has no `evaluator_result: pass` or `evaluator_result: fail`
- **THEN** the orchestrator outputs a dispatch entry with `skill: "evaluator"` (replacing Phase 1.5 hardcoded logic)

#### Scenario: LLM fallback for unmatched states
- **WHEN** an issue's state does not match any YAML rule
- **THEN** the orchestrator outputs a dispatch entry with `action: "llm_fallback"` and writes the anomaly to `progress.log`

### Requirement: State rule engine loads transitions from YAML
The system SHALL implement `engine/state_engine.py` that loads state transition rules from `rules/state-transitions/*.yaml` files. Each YAML file defines conditions and actions for one harness state.

#### Scenario: Loading rules from YAML directory
- **WHEN** `state_engine.load_rules("rules/state-transitions/")` is called
- **THEN** all `.yaml` files in the directory are parsed and indexed by `state` field

#### Scenario: Condition matching with meta fields
- **WHEN** a rule condition specifies `meta.evaluator_result == "fail"` and the issue's harness:meta contains `evaluator_result: fail`
- **THEN** the rule matches and its actions are returned

#### Scenario: Multiple rules for same state use first-match
- **WHEN** multiple rules match for the same issue
- **THEN** the first matching rule (by file order, then rule order within file) is applied

### Requirement: patrol.sh Phase 1 calls Python orchestrator
patrol.sh SHALL call `python3 -m engine.orchestrator` instead of `claude -p` for Phase 1. Phase 1.5 SHALL be removed. A rollback flag `HARNESS_USE_PYTHON_ORCH` SHALL allow reverting to LLM orchestration.

#### Scenario: Normal patrol round with Python orchestrator
- **WHEN** patrol.sh runs Phase 1 with `HARNESS_USE_PYTHON_ORCH=1` (default)
- **THEN** `python3 -m engine.orchestrator --repo $REPO --work-dir $WORK_DIR` is called and produces `dispatch-queue.json`

#### Scenario: Rollback to LLM orchestration
- **WHEN** `HARNESS_USE_PYTHON_ORCH=0` is set
- **THEN** patrol.sh falls back to `claude -p` with the orchestration SKILL.md (existing behavior)

### Requirement: Phase 0 timeout checks child issues
Phase 0 hard timeout sweep SHALL check both parent issue `updatedAt` and all child issues' `updatedAt` before resetting an issue to `harness:new`.

#### Scenario: Parent stale but child recently active
- **WHEN** a parent issue has label `harness:implementing`, parent `updatedAt` is > 30 minutes ago, but a child issue has `updatedAt` within 30 minutes
- **THEN** Phase 0 skips the reset for this issue

#### Scenario: Both parent and children stale
- **WHEN** a parent issue and all its child issues have `updatedAt` > 30 minutes ago
- **THEN** Phase 0 resets the issue to `harness:new` as before

### Requirement: Lifecycle transitions unified in Orchestration
All state label transitions SHALL be performed exclusively by the Orchestration engine. Generator SHALL NOT transition parent issues to `harness:validating`. Evaluator SHALL NOT reopen child issues.

#### Scenario: All children closed triggers validating
- **WHEN** the orchestrator detects all child issues of a parent are CLOSED and parent is `harness:implementing`
- **THEN** the orchestrator transitions parent to `harness:validating`

#### Scenario: Evaluator failure triggers child reopen
- **WHEN** the orchestrator detects `evaluator_result: fail` in harness:meta and `generator_attempts < 3`
- **THEN** the orchestrator reopens failed child issues and transitions parent to `harness:implementing`

### Requirement: /approve-plan slash command
The system SHALL recognize `/approve-plan` in issue comments when an issue is in `harness:plan-review` state. Recognition SHALL be implemented in `engine/human_review.py`.

#### Scenario: /approve-plan transitions to implementing
- **WHEN** a human comments `/approve-plan` on an issue with label `harness:plan-review`
- **THEN** the orchestrator transitions the issue to `harness:implementing`

### Requirement: Network retry for claude -p calls
patrol.sh SHALL retry `claude -p` calls once (after 30s delay) when the exit code is non-zero, for all three skill dispatch branches (planner/generator/evaluator).

#### Scenario: First attempt fails, retry succeeds
- **WHEN** `claude -p` exits non-zero for a generator dispatch
- **THEN** patrol.sh waits 30 seconds and retries once
- **AND** if retry succeeds, the patrol round continues normally

#### Scenario: Both attempts fail
- **WHEN** both `claude -p` attempts exit non-zero
- **THEN** patrol.sh logs a WARNING and continues to the next dispatch entry
