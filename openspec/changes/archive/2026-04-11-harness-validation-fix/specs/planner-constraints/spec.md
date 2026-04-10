## MODIFIED Requirements

### Requirement: Planner SHALL NOT create validation-type sub-issues
Planner MUST NOT create sub-issues whose primary purpose is executing validation, acceptance testing, E2E testing, or quality assurance. These activities are the responsibility of the harness-internal evaluator skill, not a dispatchable work item.

Planner SHALL continue to write acceptance criteria in each sub-issue body (existing behavior, unchanged).

#### Scenario: Planner encounters a task that includes E2E validation
- **WHEN** planner decomposes a large issue and identifies an "E2E 验收" or "acceptance testing" work item
- **THEN** planner MUST NOT create a sub-issue for it; instead, planner SHALL note in the parent issue plan summary that evaluator will handle end-to-end validation after all sub-issues complete

#### Scenario: Planner creates sub-issues with acceptance criteria
- **WHEN** planner creates a sub-issue for implementation work (e.g., "create Design System", "implement frontend")
- **THEN** each sub-issue body MUST contain a `## 验收标准` section with specific, testable criteria (existing behavior, unchanged)

### Requirement: Planner SHALL write overall acceptance criteria on parent issue
When planning a large requirement (5B path), Planner MUST include an `## 整体验收标准` section in the plan summary comment on the parent issue. These criteria cover integration-level concerns that no single sub-issue can verify independently.

#### Scenario: Large requirement with multiple sub-issues
- **WHEN** planner creates 2+ sub-issues for a parent issue
- **THEN** the plan summary comment on the parent issue MUST include `## 整体验收标准` with at least one criterion covering cross-sub-issue integration

#### Scenario: Overall acceptance criteria content
- **WHEN** planner writes overall acceptance criteria
- **THEN** criteria MUST be specific and testable (same standard as sub-issue criteria), covering items such as: cross-module integration, E2E user flow, visual/design consistency, overall functionality

#### Scenario: Small requirement (inline plan)
- **WHEN** planner uses the 5A (inline plan) path for a small requirement
- **THEN** overall acceptance criteria are NOT required (single-issue scope, Layer A + Layer B sufficient)
