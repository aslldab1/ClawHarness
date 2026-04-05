# ClawHarness Dispatcher

> An OpenClaw Skill that orchestrates automated Issue-to-PR pipelines.

## Commands

### harness patrol

Run one patrol cycle: scan all harness Issues, dispatch each based on current state.

```bash
harness patrol --config /path/to/project/.harness/config.yaml
```

### harness init

Initialize a project for ClawHarness:

```bash
harness init --repo owner/repo --project-dir /path/to/project
```

This creates `.harness/` directory, config template, GitHub labels, and CI workflow.

### harness validate

Run validation rules manually:

```bash
harness validate --rules-dirs rules/,.harness/rules/ --diff "$(git diff main...HEAD)"
```

## Cron Setup

Register with OpenClaw for automatic patrol every 5 minutes:

```bash
openclaw cron add \
  --name "harness-patrol" \
  --cron "*/5 * * * *" \
  --tz "Asia/Shanghai" \
  --message "harness patrol --config /path/to/.harness/config.yaml"
```

## State Machine

Issues progress through: `new` → `planning` → `plan-review` → `implementing` → `validating` → `human-review` → `done`

With `blocked` as an escape state for human intervention.

## Configuration

See `projects/_template.yaml` for the full configuration schema.
