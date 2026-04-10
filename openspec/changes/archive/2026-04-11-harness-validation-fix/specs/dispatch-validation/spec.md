## ADDED Requirements

### Requirement: patrol.sh SHALL validate dispatch-queue before dispatching
After Phase 1 (Orchestration) produces `dispatch-queue.json` and before Phase 2 (Dispatch), patrol.sh MUST run a Phase 1.5 deterministic validation on the queue contents.

#### Scenario: Validating issue missing evaluator dispatch
- **WHEN** GitHub has issue #87 with label `harness:validating` AND `dispatch-queue.json` contains no entry with `"skill": "evaluator"` for issue #87 AND no entry with `"skill": "generator"` for issue #87 (implementing rollback)
- **THEN** patrol.sh MUST inject an evaluator entry into the queue: `{"repo": "$REPO", "issue": 87, "branch": "harness/issue-87", "action": "evaluate", "skill": "evaluator", "model": "sonnet"}`

#### Scenario: Validating issue with legitimate rollback
- **WHEN** GitHub has issue #87 with label `harness:validating` AND `dispatch-queue.json` contains an entry with `"skill": "generator"` for a child of issue #87 (evaluator decided to retry)
- **THEN** patrol.sh MUST NOT inject an evaluator entry (the Orchestration rollback decision is legitimate)

#### Scenario: No validating issues
- **WHEN** no open issues have label `harness:validating`
- **THEN** Phase 1.5 MUST pass through the queue unchanged

#### Scenario: Empty queue with validating issue
- **WHEN** GitHub has issue #87 with label `harness:validating` AND `dispatch-queue.json` is empty `[]`
- **THEN** patrol.sh MUST inject an evaluator entry for issue #87

### Requirement: Phase 1.5 SHALL log all interventions
Every time Phase 1.5 modifies the dispatch queue, it MUST log the action to stdout for audit trail.

#### Scenario: Evaluator injected
- **WHEN** Phase 1.5 injects an evaluator entry for issue #87
- **THEN** patrol.sh MUST print `[patrol] Phase 1.5: Force-injected evaluator for validating issue #87`
