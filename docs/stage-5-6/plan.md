# Stage 5 and Stage 6 Plan

## Purpose

Capture the existing Stage 5/6 work as a traceable handoff. This is a retrospective plan for already completed work, not a restart or authorization to replace existing behavior.

## Stage 5: Monitoring and management

1. Reuse the current backend APIs to complete the remaining monitoring and management views in the existing frontend.
2. Keep history, decisions, alerts, and reviews within existing role/department scopes.
3. Keep clients, people/departments, and policy operations aligned with backend authorization.
4. Provide account/session information and sign-out without inventing unsupported settings.
5. Review empty/error states, dark-mode legibility, spacing, table containment, and UTF-8 text.

**Completion gate:** required pages are present, existing API workflows remain wired, and role-based visibility is preserved.

## Stage 6: Responsive and regression validation

1. Check the existing pages at desktop and narrow/mobile widths.
2. Fix layout defects in the existing frontend without deleting features or changing authorization.
3. Walk through the app as Company Manager, Department Head, and Employee.
4. Run focused regression checks and the project test suite; record both results and any environment-dependent failures.

**Completion gate:** responsive layouts are usable, role-specific navigation and data scope remain intact, and existing authentication/governance/chat/history behavior is preserved.

## Execution constraints

- Work only in the existing FastAPI/SQLAlchemy application and its browser frontend.
- Do not replace APIs, database models, provider integrations, or prompt verification.
- Do not weaken company, department, client, or prompt-security policies to make a UI flow appear successful.
- Keep each stage reviewable and report test failures without masking them.

## Status

Both stages are marked completed based on the prior implementation session. Requirements, task mapping, and currently available validation evidence are in `requirements.md`, `tasks.json`, and `validation.md`.
