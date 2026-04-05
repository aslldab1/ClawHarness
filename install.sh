#!/usr/bin/env bash
set -euo pipefail

# ClawHarness installer — run this in your project root
# Usage: bash install.sh [harness-repo-path]

HARNESS_DIR="${1:-$(dirname "$0")}"
PROJECT_DIR="$(pwd)"

echo "🦞 ClawHarness Installer"
echo "========================"
echo "Harness source: $HARNESS_DIR"
echo "Target project: $PROJECT_DIR"
echo ""

# 1. Create .harness directory
mkdir -p "$PROJECT_DIR/.harness/rules"
mkdir -p "$PROJECT_DIR/.harness/issues"
echo "✅ Created .harness/ directory"

# 2. Copy config template
if [ ! -f "$PROJECT_DIR/.harness/config.yaml" ]; then
    cp "$HARNESS_DIR/skills/harness-dispatcher/projects/_template.yaml" \
       "$PROJECT_DIR/.harness/config.yaml"
    echo "✅ Created .harness/config.yaml (edit with your repo info)"
else
    echo "⏭️  .harness/config.yaml already exists, skipping"
fi

# 3. Copy GitHub Actions workflow
mkdir -p "$PROJECT_DIR/.github/workflows"
cp "$HARNESS_DIR/.github/workflows/harness-ci.yml" \
   "$PROJECT_DIR/.github/workflows/harness-ci.yml"
echo "✅ Copied harness-ci.yml workflow"

# 4. Add .harness/issues/ to .gitignore
if ! grep -q ".harness/issues/" "$PROJECT_DIR/.gitignore" 2>/dev/null; then
    echo ".harness/issues/" >> "$PROJECT_DIR/.gitignore"
    echo "✅ Added .harness/issues/ to .gitignore"
else
    echo "⏭️  .gitignore already has .harness/issues/"
fi

echo ""
echo "🎉 Done! Next steps:"
echo "  1. Edit .harness/config.yaml with your repo info"
echo "  2. Create GitHub labels (see docs/SETUP.md)"
echo "  3. Install OpenClaw Skill: cp -r $HARNESS_DIR/skills/harness-dispatcher ~/.openclaw/workspace/skills/"
echo "  4. Register cron: openclaw cron add --name harness-patrol --cron '*/5 * * * *' --message 'harness 巡检'"
