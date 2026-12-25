# Stage 5 and Stage 6 Requirements

## Source and status

These requirements are reconstructed from the original project request in the conversation. No Stage 5/6 plan, task list, or saved browser-test artifact was present in the workspace when checked. The existing implementation is in `static/index.html`; the README documents the current role scopes and feature set.

Stage 5 and Stage 6 are recorded as completed based on the prior implementation and validation history. This document does not authorize replacing existing behavior or relaxing governance.

## Constraints

- Keep the FastAPI, SQLAlchemy, and existing browser frontend architecture.
- Preserve authentication, role- and department-based access, client restrictions, governance decisions, audit/history behavior, and prompt verification.
- Reuse existing APIs and data. Do not substitute dashboard figures or user records with mock values.
- Keep all current features and endpoints; do not bypass authorization or send prompts that governance has not allowed.
- Keep the interface responsive, readable in dark mode, and UTF-8 encoded.

## Stage 5: Monitoring and management pages

### ST5-01: Security monitoring

- Provide a dedicated security/monitoring view for recent prompt decisions and security events.
- Show allowed, review, and blocked outcomes with clear severity/status indicators.
- Include alert resolution and department-appropriate activity where authorized.
- Preserve the existing audit trail and governance checks.

### ST5-02: Prompt history and decisions

- Show authorized conversation history and recent policy decisions.
- Make the decision and its governance checks understandable without widening access to prompt contents.
- Keep employee, department-head, and manager data scopes intact.

### ST5-03: Reviews

- Show prompts held for review to the authorized department head or manager.
- Allow the existing approve/reject workflow and preserve its audit behavior.
- Do not expose other departments' review items.

### ST5-04: Management

- Provide the existing clients and people/departments management workflows.
- Show or edit records only within the signed-in user's existing permissions.
- Expose global policy controls only to the manager and department policy controls only to their authorized department roles.

### ST5-05: Settings and page quality

- Show useful account/session information and provide sign-out without inventing account settings.
- Use consistent spacing, buttons, forms, cards, and readable empty/error states across the Stage 5 pages.
- Prevent tables, forms, and navigation from wrapping or overflowing.

## Stage 6: Responsive and regression validation

### ST6-01: Responsive behavior

- Validate desktop and narrow/mobile layouts for the sidebar, page content, cards, forms, and tables.
- Fix observed horizontal overflow and inconsistent alignment without removing functionality.

### ST6-02: Role-based behavior

- Validate the Company Manager, Department Head, and Employee experiences.
- Confirm each role sees only the navigation items and records authorized by existing RBAC.
- Confirm department heads remain scoped to their department and employees retain their restricted/personal views.

### ST6-03: Existing functionality

- Recheck authentication, governed chat, prompt verification, history, decisions, alerts, reviews, analytics, client access, and policy management.
- Confirm that only allowed prompts reach providers and that verification remains tied to the exact prompt/provider.

### ST6-04: Text and presentation

- Check UTF-8 text, dark-mode contrast, empty/error states, chart readability, table containment, and responsive navigation.

## Role scope summary

| Capability | Company Manager | Department Head | Employee |
|---|---|---|---|
| Company-wide dashboard and management | Yes | No | No |
| Department dashboard/activity | All departments | Own department | Authorized personal/department views |
| People, clients, and policies | Company-wide | Own department, where permitted | No management controls |
| Security alerts, reviews, and reports | Company-wide | Own department | Only explicitly authorized views |
| AI chat | Company-wide scope | Department scope | Authorized department/client scope |

The server remains the authority for access decisions; hiding a navigation item is not a substitute for backend authorization.
