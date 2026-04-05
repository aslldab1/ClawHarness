# Setup Guide

This document covers how to install ClawHarness into your project and configure it for automated development workflows.

## Prerequisites

- **Python 3.11+** — ClawHarness engine and rule loader require Python 3.11 or later.
- **GitHub repository** — The target project must be hosted on GitHub (Issues and Actions are used).
- **OpenClaw** — The OpenClaw agent must be installed and running on your machine. It acts as the dispatcher/scheduler.
- **gh CLI** — GitHub CLI (`gh`) must be installed and authenticated (`gh auth login`).

## Install to Your Project

### Option A: Install Script

```bash
curl -fsSL https://raw.githubusercontent.com/YOUR_ORG/ClawHarness/main/install.sh | bash -s -- /path/to/your/project
```

This copies the harness engine, default rules, and skill definition into your project.

### Option B: Manual Setup

1. Clone or copy the ClawHarness repository:
   ```bash
   git clone https://github.com/YOUR_ORG/ClawHarness.git
   ```

2. Install Python dependencies:
   ```bash
   cd ClawHarness
   pip install -e ".[dev]"
   ```

3. Copy the default rules and skill into your target project:
   ```bash
   cp -r rules/ /path/to/your/project/.harness/rules/
   cp -r skills/harness-dispatcher/ /path/to/your/project/.openclaw/skills/harness-dispatcher/
   ```

## Configure OpenClaw

1. Copy the dispatcher skill into your OpenClaw skills directory:
   ```bash
   cp -r skills/harness-dispatcher/ ~/.openclaw/skills/harness-dispatcher/
   ```

2. Register the cron schedule in OpenClaw. Add to your OpenClaw cron config:
   ```yaml
   - name: harness-dispatcher
     schedule: "*/5 * * * *"   # Every 5 minutes
     skill: harness-dispatcher
     args:
       repo: "owner/repo-name"
   ```

3. Verify the skill is registered:
   ```bash
   openclaw skill list | grep harness
   ```

## Create GitHub Labels

ClawHarness uses Issue labels to drive its state machine. Create these 8 labels in your GitHub repository:

| Label | Color | Description |
|-------|-------|-------------|
| `harness:new` | `#0E8A16` (green) | New issue, awaiting planning |
| `harness:planning` | `#1D76DB` (blue) | Plan is being generated |
| `harness:plan-review` | `#FBCA04` (yellow) | Plan ready, awaiting human approval |
| `harness:implementing` | `#1D76DB` (blue) | Code implementation in progress |
| `harness:validating` | `#D93F0B` (orange) | Automated validation running |
| `harness:human-review` | `#FBCA04` (yellow) | Validation passed, awaiting human review |
| `harness:done` | `#0E8A16` (green) | Completed and merged |
| `harness:blocked` | `#B60205` (red) | Blocked, needs human intervention |

Create them with `gh`:

```bash
gh label create "harness:new"          --color "0E8A16" --description "New issue, awaiting planning"
gh label create "harness:planning"     --color "1D76DB" --description "Plan is being generated"
gh label create "harness:plan-review"  --color "FBCA04" --description "Plan ready, awaiting human approval"
gh label create "harness:implementing" --color "1D76DB" --description "Code implementation in progress"
gh label create "harness:validating"   --color "D93F0B" --description "Automated validation running"
gh label create "harness:human-review" --color "FBCA04" --description "Validation passed, awaiting human review"
gh label create "harness:done"         --color "0E8A16" --description "Completed and merged"
gh label create "harness:blocked"      --color "B60205" --description "Blocked, needs human intervention"
```

## Usage Flow

Once everything is set up, the workflow is:

1. **Create an Issue** — Write a GitHub Issue describing the feature or bug fix.
2. **Add the label** — Apply `harness:new` to the Issue to enter the pipeline.
3. **Wait for planning** — OpenClaw dispatches the planner agent. The Issue transitions to `harness:planning`, then `harness:plan-review` when the plan is ready.
4. **Approve the plan** — Review the plan comment on the Issue. Approve by removing `harness:plan-review` and adding `harness:implementing`.
5. **Automated implementation** — Claude Code or Codex implements subtasks. Progress is tracked in `progress.json`.
6. **Automated validation** — L1/L2/L3 rules run automatically. If validation fails, the agent retries (up to `max_attempts`).
7. **Human review** — When validation passes, the Issue moves to `harness:human-review`. Review the PR and merge.

## Add Project-Specific Rules

To add validation rules specific to your project:

1. Create the rules directory:
   ```bash
   mkdir -p .harness/rules/L1-ci .harness/rules/L2-e2e .harness/rules/L3-review
   ```

2. Copy the template and customize:
   ```bash
   cp /path/to/ClawHarness/rules/_template.yaml .harness/rules/L1-ci/my-rule.yaml
   ```

3. Edit the rule file and commit. See `docs/RULES.md` for the full rule format reference.
