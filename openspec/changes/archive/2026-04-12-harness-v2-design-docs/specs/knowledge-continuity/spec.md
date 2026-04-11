## ADDED Requirements

### Requirement: Patrol round summary archive
patrol.sh SHALL generate a structured summary at the end of each round and append it to `$WORK_DIR/progress.log`. The summary SHALL also be archived as `$WORK_DIR/archive/summary-$TS.json`.

#### Scenario: Normal round produces summary
- **WHEN** a patrol round completes (whether or not tasks were dispatched)
- **THEN** a summary line is appended to `progress.log` containing: timestamp, processed issue numbers, dispatched skills, exit codes, total duration, LLM fallback count, anomalies

#### Scenario: JSON archive created
- **WHEN** a patrol round completes
- **THEN** a structured JSON file is written to `$WORK_DIR/archive/summary-$TS.json` with all summary fields

#### Scenario: Orchestrator reads recent progress
- **WHEN** the Python orchestrator starts a new round
- **THEN** it reads the last 5 entries from `progress.log` to understand recent history (e.g., repeated failures, fallback trends)

### Requirement: Known-issues knowledge base
The system SHALL maintain `docs/known-issues.md` as a structured knowledge base of discovered issues, organized by module. CLAUDE.md SHALL reference this file.

#### Scenario: Knowledge base structure
- **WHEN** `docs/known-issues.md` is created
- **THEN** it contains sections organized by module (Orchestration, Planner, Generator, Evaluator, patrol.sh) with entries in the format: `[症状] [根因] [修复] [教训]`

#### Scenario: CLAUDE.md references knowledge base
- **WHEN** CLAUDE.md is updated
- **THEN** it includes the principle: "迭代 harness Skill 前必须先阅读 docs/known-issues.md"

### Requirement: CLAUDE.md determinism-first principle
CLAUDE.md SHALL include the design principle: "能用确定性代码（Python/Shell）实现的逻辑，不要用 LLM 判断。LLM 只用于真正需要判断力的场景。每新增一个 LLM 判断步骤，必须同时考虑：该步骤失败时的确定性 fallback 是什么？"

#### Scenario: Principle present in CLAUDE.md
- **WHEN** a developer reads CLAUDE.md
- **THEN** the determinism-first principle is listed under development principles

### Requirement: Skill modification norms
CLAUDE.md SHALL define a structured process for modifying Skills: (1) check known-issues.md first, (2) record changes in known-issues.md, (3) rules organized as MUST/MUST NOT at Skill end, (4) consider refactoring when Skill exceeds 400 lines.

#### Scenario: Skill modification follows norms
- **WHEN** a developer modifies a SKILL.md file
- **THEN** they first check known-issues.md for related entries and record their change afterward
