## ADDED Requirements

### Requirement: Dispatch contract validator blocks invalid sub-issues
The system SHALL implement `engine/contract_validator.py` with a `validate_for_generator(issue_title, issue_body)` function that performs deterministic checks before dispatching Generator. Validation failure SHALL prevent dispatch and transition the issue to `harness:blocked`.

#### Scenario: Sub-issue with forbidden title keyword
- **WHEN** a sub-issue title contains any of ["验收", "评测", "evaluator", "e2e test", "acceptance"]
- **THEN** validation fails with error "禁止创建验收类子 issue"
- **AND** the issue is transitioned to `harness:blocked` with a comment listing the violation

#### Scenario: Sub-issue missing required sections
- **WHEN** a sub-issue body does not contain `## 任务描述` or `## 验收标准`
- **THEN** validation fails with error listing missing sections

#### Scenario: Frontend task without design constraints
- **WHEN** a sub-issue body contains `has_frontend: true` but lacks both `stitch_screens` and `设计约束` in the body
- **THEN** validation fails with error "前端任务缺少设计约束"

#### Scenario: Vague acceptance criteria detected
- **WHEN** a sub-issue's acceptance criteria contain vague phrases ["功能正常", "页面美观", "用户体验好", "正常工作"]
- **THEN** validation fails with error listing the vague criteria

#### Scenario: Valid sub-issue passes all checks
- **WHEN** a sub-issue has no forbidden keywords, contains all required sections, and has specific acceptance criteria
- **THEN** validation passes and dispatch proceeds normally

### Requirement: Planner produces PRP-style sub-issues (tiered by complexity)
Planner SKILL.md SHALL define two template tiers for sub-issue bodies. The tier SHALL be determined by the complexity assessment in Planner Step 4.

#### Scenario: Simple task uses lightweight template
- **WHEN** Planner assesses a task as simple (single file, no new dependencies, <=1 sub-issue)
- **THEN** the sub-issue body uses the lightweight template: `## 任务描述` + `## 验收标准` (each criterion with validation method)

#### Scenario: Complex task uses full PRP template
- **WHEN** Planner assesses a task as complex (multi-module, frontend, new dependencies)
- **THEN** the sub-issue body uses the full PRP template with all sections: `## Harness Metadata` + `## 执行上下文 (CONTEXT)` + `## 代码库惯例 (PATTERNS TO MIRROR)` + `## 任务描述 (ACTION)` + `## 已知陷阱 (GOTCHAS)` + `## 验收标准 (VALIDATE)`

#### Scenario: PRP self-check before creating sub-issue
- **WHEN** Planner is about to create a complex sub-issue
- **THEN** Planner verifies: (1) CONTEXT section has all implementation-affecting info, (2) PATTERNS section has actual code snippets with source references, (3) GOTCHAS section covers known-issues.md entries for the module, (4) VALIDATE section has explicit check method for each criterion, (5) frontend tasks include Stitch screen ID

### Requirement: Generator pre-flight context check
Generator SKILL.md SHALL include a Step 2.5 "Pre-flight Context Check" between reading the sub-issue (Step 2) and starting TDD (Step 4). The check SHALL verify context completeness and stop execution if critical context is missing.

#### Scenario: Context complete, proceed to TDD
- **WHEN** Generator reads a sub-issue with complete context (tech stack known, related files identified, design constraints present for frontend tasks, validation methods clear)
- **THEN** Generator proceeds to Step 4 (TDD implementation)

#### Scenario: Context missing, stop with NEEDS_CONTEXT
- **WHEN** Generator reads a sub-issue where `## 执行上下文` is empty or contains only indirect references like "参考父 issue"
- **THEN** Generator comments "NEEDS_CONTEXT: 执行上下文不完整，无法开始实现" on the sub-issue and exits

#### Scenario: Missing design constraints for frontend task
- **WHEN** Generator reads a sub-issue with frontend changes but no design constraints (no Stitch screen ID, no color/layout requirements)
- **THEN** Generator comments "NEEDS_CONTEXT: 缺少设计约束" on the sub-issue and exits

### Requirement: Acceptance criteria must include validation method
Every acceptance criterion in sub-issue bodies SHALL follow the format: `- [ ] <criterion> → 验证: <check method>`. Planner SKILL.md SHALL enforce this format. Evaluator SHALL prioritize executing the specified check method over LLM judgment.

#### Scenario: Criterion with command-based validation
- **WHEN** a criterion specifies `→ 验证: pytest tests/test_api.py::test_comments -v`
- **THEN** Evaluator runs the command and uses exit code to determine PASS/FAIL

#### Scenario: Criterion with manual verification steps
- **WHEN** a criterion specifies `→ 验证: 打开 /dashboard → 确认卡片数量为 3`
- **THEN** Evaluator uses Playwright to execute the steps and screenshots to verify

#### Scenario: Criterion without validation method
- **WHEN** Evaluator encounters a criterion without `→ 验证:` suffix
- **THEN** Evaluator falls back to LLM judgment but flags the criterion as "missing validation method" in the report

### Requirement: Evaluator feedback location is explicit
Generator SKILL.md SHALL specify exactly where to find Evaluator feedback during retry scenarios: (1) the most recent comment on the sub-issue containing "验收反馈", (2) the harness:meta `last_fail_reason` field on the parent issue.

#### Scenario: Generator retry reads evaluator feedback
- **WHEN** Generator is retrying a sub-issue (has previous Evaluator comment)
- **THEN** Generator reads the most recent "验收反馈" comment on the sub-issue AND reads `last_fail_reason` from parent issue harness:meta before starting TDD

### Requirement: Evaluator deterministic frontend checks
Evaluator SHALL add deterministic checks before LLM-based T2/T4 assessment: console.error count, uncaught exceptions, network 4xx/5xx request count, link validity (all `<a href>` return 200).

#### Scenario: Console errors trigger T4 flag
- **WHEN** Playwright detects > 0 `console.error` messages during page load
- **THEN** Evaluator records each error in the T4 section and the overall T4 score is capped at 2

#### Scenario: Dead links detected
- **WHEN** any `<a href>` on the page returns HTTP 4xx/5xx
- **THEN** Evaluator records the dead links and flags them in T4 report

### Requirement: Rule timeout is configurable
`engine/rule_executor.py` SHALL read an optional `timeout` field from YAML rule definitions. Default timeout remains 300 seconds. Per-rule timeout overrides the default.

#### Scenario: Rule with custom timeout
- **WHEN** a YAML rule specifies `timeout: 600`
- **THEN** rule_executor uses 600 seconds as the timeout for that rule's command execution

#### Scenario: Rule without timeout field
- **WHEN** a YAML rule does not specify `timeout`
- **THEN** rule_executor uses the default 300 seconds

### Requirement: patrol.sh injects parent issue context for Generator
patrol.sh SHALL fetch the parent issue's title, body, and overall acceptance criteria when dispatching Generator for a child issue, and inject this context into the Generator prompt.

#### Scenario: Parent context injected into generator prompt
- **WHEN** patrol.sh dispatches Generator for child issue #91 (parent: #86)
- **THEN** the Generator prompt includes a `## 父 issue 上下文` section with parent #86's title, body excerpt, and overall acceptance criteria
