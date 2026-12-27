<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1345216b6714c28a466425f353867dcddeec1637 -->
# Team Knowledge

Notes for this project. Solis does not load this folder yet, so no agent reads these files.

## Suggested Contents

- Company coding standards and conventions
- Architectural decisions and tech stack preferences
- Domain-specific terminology and business rules
- Project-specific patterns and anti-patterns

## Directory Structure

> This table is a snapshot — the authoritative mapping lives in each agent's frontmatter in `agent-templates/*.md`.

| Directory | Purpose | Example files |
|-----------|---------|---------------|
| `shared/` | Team-wide standards | coding-standards.md, api-conventions.md |
| `solis-architect/` | Architecture decisions | tech-stack.md, infrastructure-preferences.md |
| `solis-implementer/` | Coding patterns | db-conventions.md, error-handling.md |
| `solis-tester/` | Testing standards | test-strategy.md, coverage-requirements.md |
| `solis-design/` | UX/UI guidelines | design-system.md, accessibility.md |
| `solis-product/` | Product context | roadmap.md, personas.md |
| `solis-devsecops/` | Security policies | security-baseline.md, compliance-rules.md |
| `solis-operations/` | Ops runbooks | monitoring.md, incident-response.md |
| `solis-compliance/` | Compliance standards | data-governance.md, audit-requirements.md |
| `solis-aws-platform/` | Cloud infrastructure | account-structure.md, service-limits.md |
| `solis-pipeline-deploy/` | CI/CD configuration | pipeline-standards.md, deployment-gates.md |
| `solis-product/` | Project management | sprint-cadence.md, definition-of-done.md |

## Format

Any `.md` file can go in a directory. No special naming required. Keep files focused — one topic per file works best.
