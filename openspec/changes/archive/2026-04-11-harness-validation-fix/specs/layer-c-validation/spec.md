## ADDED Requirements

### Requirement: Evaluator SHALL execute Layer C overall validation
After completing Layer A (project-level YAML rules) and Layer B (sub-issue acceptance criteria), Evaluator MUST execute Layer C: read the `## 整体验收标准` section from the Planner's plan summary comment on the parent issue, and evaluate each criterion against the current codebase/diff.

#### Scenario: Parent issue has overall acceptance criteria
- **WHEN** evaluator runs on parent issue #87 AND the plan summary comment contains `## 整体验收标准` with 3 criteria
- **THEN** evaluator MUST evaluate all 3 criteria and include results in the validation report under a "Layer C — 整体验收" section

#### Scenario: Parent issue has no overall acceptance criteria
- **WHEN** evaluator runs on parent issue #87 AND no comment contains `## 整体验收标准`
- **THEN** evaluator SHALL skip Layer C and proceed with Layer A + Layer B results only (backwards compatible with small requirements)

#### Scenario: Layer C failure
- **WHEN** evaluator finds a Layer C criterion marked as FAIL
- **THEN** the overall validation result MUST be FAIL, same as Layer A or Layer B failures; evaluator SHALL include specific failure reasons in the report to guide generator retry

### Requirement: Layer C report format
Evaluator MUST include Layer C results in the validation report using a consistent table format, matching Layer A and Layer B formatting.

#### Scenario: Layer C section in validation report
- **WHEN** evaluator generates the validation report with Layer C results
- **THEN** the report MUST include a section `### Layer C — 整体验收` with columns: 标准 | 结果 | 理由
