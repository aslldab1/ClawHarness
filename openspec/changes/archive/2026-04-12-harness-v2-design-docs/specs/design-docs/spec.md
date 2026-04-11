## ADDED Requirements

### Requirement: Technical design document hierarchy
The system SHALL produce a set of HTML documents in `docs/design/` with a master-detail structure: one index page (overview) linking to sub-module detail pages. All pages SHALL use Canvas for diagrams (no ASCII art).

#### Scenario: Index page exists with architecture overview
- **WHEN** a user opens `docs/design/index.html`
- **THEN** they see: project overview, state machine diagram (Canvas), module relationship diagram (Canvas), navigation links to all sub-module pages

#### Scenario: Sub-module pages exist for each major component
- **WHEN** a user navigates from the index page
- **THEN** they can access detail pages for: orchestrator-engine, skill-contracts, evaluator-pipeline, knowledge-system

#### Scenario: Shared styles and navigation
- **WHEN** any design doc page is loaded
- **THEN** it includes `_shared.css` for consistent dark-theme styling and `_shared.js` for navigation bar and Canvas drawing utilities

### Requirement: Design docs auto-update on code changes
CLAUDE.md SHALL require that `docs/design/` is checked and updated whenever harness code changes. The update-docs skill SHALL include `docs/design/` in its scope.

#### Scenario: Code change triggers doc check
- **WHEN** a developer modifies files in `engine/`, `skills/`, `scripts/`, or `rules/`
- **THEN** the update-docs process verifies that `docs/design/` reflects the current architecture

#### Scenario: Sub-module doc updated independently
- **WHEN** only `engine/orchestrator.py` changes
- **THEN** only `docs/design/orchestrator-engine.html` needs updating (not the entire doc set)

### Requirement: Interactive review support
Design doc pages SHALL include interactive elements for human review: checkboxes for section approval, comment input fields, and a "Generate Feedback Prompt" button that produces structured feedback text.

#### Scenario: Review feedback generation
- **WHEN** a reviewer checks/unchecks items and clicks "Generate Feedback Prompt"
- **THEN** a formatted text block is generated containing approved items, skipped items, and comments, suitable for pasting into a Claude conversation
