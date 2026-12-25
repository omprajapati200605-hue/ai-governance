# Stage 5 and Stage 6 Validation Record

## Scope and evidence availability

The prior implementation session reported browser checks for the manager, department-head, and employee experiences, including responsive overflow checks, employee navigation permissions, and department-scoped history. Those browser logs/screenshots were not saved in this workspace. The source and automated test files listed below are available for inspection.

## Automated suite

Run on 2026-12-23 with an isolated temporary SQLite database. Provider API keys were overridden with placeholders so tests could not make billable external calls.

Command:

```powershell
python -m pytest -q
```

Result: **62 passed, 2 failed**.

The two failures are provider-configuration-dependent tests:

- `tests/test_platform.py::test_chat_exposes_provider_reported_token_usage` expected `model_usage`, but the test environment deliberately had the OpenAI provider key disabled.
- `tests/test_platform.py::test_gemini_optimization_uses_exact_counts_after_governance` expected an enabled Gemini provider, but the test environment deliberately had the Gemini provider key disabled.

No application code was changed to suppress these failures. To validate those two tests, configure test-only provider availability with mocked provider calls; do not use live production keys or allow real provider requests.

## Focused regression checks

The Stage 5/6 role-scope, review, policy, management, UTF-8, and optimization/governance regressions were run with the same isolated-database and no-live-provider configuration.

Result: **9 passed**.

The tasks JSON was also parsed successfully: 2 stages and 8 tasks.

## Relevant automated coverage

- `tests/test_platform.py::test_chat_page_serves_utf8_html`
- `tests/test_platform.py::test_client_access`
- `tests/test_platform.py::test_review_flow`
- `tests/test_platform.py::test_policy_rules`
- `tests/test_platform.py::test_manager_user_admin`
- `tests/test_platform.py::test_department_head_manages_department_people_and_clients`
- `tests/test_platform.py::test_optimization_history_and_analytics_follow_role_scope`
- `tests/test_platform.py::test_default_optimizer_uses_semantic_provider_only_after_governance`

## Existing implementation evidence

- Sidebar route definitions and role gates: `static/index.html`
- History, decisions, alerts, reviews, analytics, clients, people/departments, policies, and settings views: `static/index.html`
- API and governance decisions: `app/main.py`, `app/governance.py`, and `app/rbac.py`
- Role capabilities and current routes: `README.md`

## Remaining validation recommendation

Before a production or portfolio release, rerun the two provider-dependent tests with mocked provider calls and test-only provider configuration, then repeat the three-role browser walkthrough on desktop and a narrow viewport. Do not weaken the department/client policy checks to make an out-of-scope prompt pass.
