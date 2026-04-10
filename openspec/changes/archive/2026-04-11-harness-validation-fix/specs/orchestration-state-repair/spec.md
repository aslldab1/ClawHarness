## MODIFIED Requirements

### Requirement: Orchestration SHALL only use harness:meta for evaluator status
When an issue is in `harness:validating` state, Orchestration MUST determine evaluator completion status exclusively from the `evaluator_result` field in `harness:meta` comments. Orchestration MUST NOT infer evaluator completion from the content, format, or presence of any other comments on the issue.

#### Scenario: Issue in validating with no evaluator_result in meta
- **WHEN** issue #87 has label `harness:validating` AND no `harness:meta` comment contains `evaluator_result: pass` or `evaluator_result: fail`
- **THEN** Orchestration MUST dispatch evaluator for #87, regardless of any other comments present on the issue

#### Scenario: Generator comment resembles evaluator report
- **WHEN** issue #87 has label `harness:validating` AND a non-meta comment contains "验收报告" or a pass/fail table format
- **THEN** Orchestration MUST ignore that comment for state determination and MUST still dispatch evaluator

#### Scenario: Valid evaluator completion
- **WHEN** issue #87 has label `harness:validating` AND the latest `harness:meta` comment contains `evaluator_result: pass`
- **THEN** Orchestration MAY proceed with post-evaluator flow (human-review transition)

### Requirement: Orchestration SHALL ignore pre-replan PRs
After a `/replan` command is processed, Orchestration MUST ignore any PR that was created or merged before the replan timestamp. Orchestration SHALL only consider PRs whose number is recorded in the current round's `harness:meta` comment.

#### Scenario: Replan with stale MERGED PR
- **WHEN** issue #87 was replanned at T1 AND PR #92 was merged before T1
- **THEN** Orchestration MUST NOT use PR #92 as evidence of flow completion; only a PR created after T1 and recorded in meta is valid

#### Scenario: Replan closes old PR
- **WHEN** Orchestration processes a `/replan` command for issue #87
- **THEN** Orchestration MUST close any open PR on branch `harness/issue-87` before switching label to `harness:planning` (already implemented in §3.5.2, this spec codifies the requirement)

### Requirement: Orchestration SHALL record current PR in meta
When evaluator creates a Draft PR after successful validation, the PR number MUST be recorded in the `harness:meta` comment. Orchestration SHALL only consider this recorded PR number as the authoritative PR for the current round.

#### Scenario: Evaluator creates Draft PR
- **WHEN** evaluator passes validation and creates Draft PR #99 for issue #87
- **THEN** the `harness:meta` comment MUST include `current_pr: 99`

#### Scenario: Orchestration checks PR status
- **WHEN** Orchestration reads state for issue #87 in `harness:human-review`
- **THEN** Orchestration SHALL use the PR number from `current_pr` in meta, not search for PRs by branch name
