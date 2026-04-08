# Rule Extension Guide

This document explains how to write, organize, and manage validation rules in ClawHarness.

## Quick Start

1. Copy the template:
   ```bash
   cp rules/_template.yaml rules/L1-ci/my-rule.yaml
   ```
2. Edit the file — fill in `id`, `name`, `type`, and type-specific fields.
3. Commit. The rule is picked up automatically on the next validation run.

## Rule File Format

Every rule is a single YAML file with these fields:

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `id` | Yes | string | Unique identifier (e.g., `l1-lint`, `l3-security-review`) |
| `layer` | Yes | `L1` / `L2` / `L3` | Validation layer this rule belongs to |
| `name` | Yes | string | Human-readable name shown in reports |
| `severity` | Yes | `required` / `recommended` / `info` | How failures affect the overall verdict |
| `type` | Yes | `command` / `grep` / `llm` | Execution strategy |
| `enabled` | No | boolean | Default `true`. Set `false` to disable without deleting. |

### Severity Levels

- **`required`** — A failure causes the entire validation to FAIL. Must be fixed before merge.
- **`recommended`** — A failure is reported as WARN but does not block the pipeline.
- **`info`** — Displayed in the report for awareness only. Never affects the verdict.

## Rule Types

### `command` — Run a Shell Command

Executes a shell command. PASS if exit code is 0 (or stdout matches `pass_pattern`).

| Field | Required | Description |
|-------|----------|-------------|
| `command` | Yes | Shell command to execute |
| `pass_pattern` | No | Regex pattern; if set, stdout must match for PASS |
| `fail_message` | No | Message shown on failure |

**Example** (`rules/L1-ci/lint.yaml`):

```yaml
id: l1-lint
layer: L1
name: "Lint check (ruff)"
severity: required
type: command
command: "ruff check src/ --output-format=text"
fail_message: "Lint errors found. Run 'ruff check src/' to see details."
```

### `grep` — Pattern Match on Files

Searches files or directories with a regex. FAIL if the pattern is found (useful for catching prohibited patterns).

| Field | Required | Description |
|-------|----------|-------------|
| `pattern` | Yes | Regex pattern to search for |
| `target` | Yes | File path or directory to search in |
| `fail_message` | No | Message shown when pattern is found |

**Example** (`rules/L1-ci/no-debugger.yaml`):

```yaml
id: l1-no-debugger
layer: L1
name: "No debugger statements"
severity: required
type: grep
pattern: "import pdb|breakpoint\\(\\)|debugger;"
target: "src/"
fail_message: "Debugger statements found in source code."
```

### `llm` — LLM-Powered Review

Sends context to an LLM and asks it to judge PASS or FAIL based on criteria.

| Field | Required | Description |
|-------|----------|-------------|
| `prompt` | Yes | The review instruction sent to the LLM |
| `context` | Yes | List of context sources (see Context Variables below) |
| `pass_criteria` | Yes | Description of what constitutes a PASS |
| `fail_criteria` | Yes | Description of what constitutes a FAIL |

**Example** (`rules/L3-review/security-review.yaml`):

```yaml
id: l3-security-review
layer: L3
name: "Security review"
severity: required
type: llm
prompt: "Review the following diff for security vulnerabilities, hardcoded secrets, and injection risks."
context:
  - "diff"
  - "file:CLAUDE.md"
pass_criteria: "No critical security issues found."
fail_criteria: "Critical security vulnerability or hardcoded secret detected."
```

## Context Variables

LLM rules accept a `context` list. Each entry is resolved before being sent to the LLM:

| Variable | Resolves To |
|----------|-------------|
| `diff` | The git diff of changes in the current PR/branch |
| `screenshots` | Captured screenshots from E2E test runs (if available) |
| `file:<path>` | Contents of a specific file (e.g., `file:CLAUDE.md`, `file:src/main.py`) |

Multiple context entries are concatenated and sent as the LLM's input alongside the `prompt`.

## Directory Conventions

Rules are organized by validation layer:

```
rules/
  _schema.yaml          # YAML schema definition for rule files
  _template.yaml        # Blank template — copy this to start a new rule
  L1-ci/                # Layer 1: CI gate rules (lint, tests, coverage)
  L2-e2e/               # Layer 2: End-to-end test rules (page checks, flows)
  L3-review/            # Layer 3: LLM-powered review rules (security, quality)
```

### Project-Specific Rules

Individual projects can add their own rules in a `.harness/rules/` directory at the project root. These are loaded in addition to the built-in rules in `rules/`. The same format and directory structure applies:

```
.harness/
  rules/
    L1-ci/
      my-project-lint.yaml
    L3-review/
      my-project-review.yaml
```

Project-specific rules take precedence over built-in rules with the same `id`.

## Metadata Fields

Optional fields for tracking rule provenance:

| Field | Type | Description |
|-------|------|-------------|
| `added_by` | string | Who added this rule (person or agent) |
| `added_at` | string | ISO 8601 date when the rule was added |
| `reason` | string | Why this rule exists (link to issue, incident, etc.) |

**Example**:

```yaml
added_by: "claude"
added_at: "2026-04-01"
reason: "Added after incident #42 — debugger left in production code"
```

## FAQ

### How should I name rule files?

Use a descriptive kebab-case name that reflects what the rule checks. Prefix with the layer for clarity:
- `lint.yaml`, `unit-tests.yaml`, `coverage.yaml` (L1)
- `page-accessible.yaml`, `login-flow.yaml` (L2)
- `security-review.yaml`, `code-quality.yaml` (L3)

### How do I disable a rule without deleting it?

Set `enabled: false` in the rule file:

```yaml
enabled: false
```

The rule loader will skip disabled rules.

### What happens when two rules have the same `id`?

Project-specific rules (`.harness/rules/`) override built-in rules (`rules/`) when they share the same `id`. Within the same directory, duplicate IDs are an error and the rule loader will reject them.

### Can I test a rule before committing?

Run the rule loader to verify your rule parses correctly:

```bash
python3 -c "from engine.rule_loader import load_rules; print(load_rules('rules/'))"
```

For command-type rules, you can also run the command directly to check its behavior.

### What order are rules executed in?

Rules are executed in layer order: L1 first, then L2, then L3. Within a layer, execution order is alphabetical by file name. All layers are always executed regardless of failures — the report shows all results.
