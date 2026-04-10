## MODIFIED Requirements

### Requirement: Generator SHALL only post comments on sub-issues
Generator MUST post execution summaries, progress updates, and completion reports exclusively on the sub-issue it is working on. Generator MUST NOT post any comment on the parent issue.

The parent issue comment space is reserved for: Orchestration (harness:meta), Evaluator (validation reports), Planner (plan summaries), and human reviewers.

#### Scenario: Generator completes a sub-issue
- **WHEN** generator finishes implementing sub-issue #94 (child of parent #87)
- **THEN** generator posts the execution summary comment on #94 only, and MUST NOT post any comment on #87

#### Scenario: Generator encounters a sub-issue with "验收" in its description
- **WHEN** generator is dispatched for a sub-issue whose title or body contains "验收", "E2E 测试", or "acceptance test"
- **THEN** generator MUST still only post on the sub-issue, never on the parent issue (this scenario should not occur after planner-constraints fix, but defense-in-depth)
