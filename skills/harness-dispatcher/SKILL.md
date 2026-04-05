# ClawHarness Dispatcher

> An OpenClaw Skill that orchestrates automated Issue-to-PR pipelines using
> the ClawHarness engine.

## What It Does

The Harness Dispatcher watches configured GitHub repositories for new Issues
matching a label prefix (e.g., `harness:ready`). When triggered, it:

1. **Plans** — Invokes the Planner agent to decompose the Issue into subtasks
   and route each to `claude` or `codex`.
2. **Codes** — Dispatches subtasks to the Coder agent (sequentially, respecting
   dependencies).
3. **Validates** — Runs the L1/L2/L3 rule layers against the resulting changes.
4. **Reports** — Posts a summary comment on the Issue and opens a PR if all
   checks pass.

## Trigger

- **Cron**: Runs every 15 minutes by default (configurable).
- **Manual**: `claw run harness-dispatcher --repo owner/repo --issue 42`

## Configuration

Project-specific settings live in `projects/<project-name>.yaml`. See
`projects/_template.yaml` for the full schema.

Key settings:

| Setting | Default | Description |
|---------|---------|-------------|
| `repo` | (required) | GitHub repository (`owner/name`) |
| `label_prefix` | `harness:` | Issue label prefix to match |
| `planner.model` | `claude-sonnet-4-20250514` | Model for planning |
| `coder.model` | `claude-sonnet-4-20250514` | Model for coding |
| `validator.model` | `claude-sonnet-4-20250514` | Model for validation |
| `notify.channel` | `github` | Where to post results (`github`, `slack`) |
| `cron` | `*/15 * * * *` | Cron schedule expression |

## Installation

```bash
# Clone the skill into your OpenClaw skills directory
claw install harness-dispatcher

# Or manually
git clone https://github.com/aslldab1/ClawHarness.git ~/.openclaw/skills/harness-dispatcher
```

## Dependencies

- Python 3.11+
- `gh` CLI (authenticated)
- Docker (for sandbox-based E2E rules)
- OpenClaw runtime

## Files

```
skills/harness-dispatcher/
  SKILL.md                       # This file
  projects/
    _template.yaml               # Project config template
    <project-name>.yaml          # Per-project config
```
