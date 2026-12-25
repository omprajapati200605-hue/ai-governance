# Locust Load Test

This harness exercises the existing application flow: per-user OAuth login,
local prompt optimization/verification, and authenticated `/ai/chat` requests.
It does not call provider APIs directly. The default provider is the app's
`mock` provider, so only test deployments where `mock` is enabled are suitable
for the default run.

## Cohort mapping

The application has no Cybersecurity department. The 50-user profile therefore
uses the real accounts and keeps their real RBAC:

| Load-test cohort | Accounts |
|---|---:|
| Company Manager | 1 manager account from environment variables |
| Research & Development | 10 `Research` employees |
| HR | 10 `HR` employees |
| Finance / Accounting | 10 `Accounting` employees |
| Security-test cohort | 10 `Marketing` + 9 `Customer Support` employees |

The last row tests defensive security prompts and prompt-injection detection
under the users' actual department policies. It does not pretend those users
belong to a Cybersecurity department.

The employee accounts are read from the ignored project-root
`seed_credentials.csv` by default. The manager credentials must be provided
through `LOCUST_MANAGER_EMAIL` and `LOCUST_MANAGER_PASSWORD`. Passwords and JWTs
are never logged or written to the governance summary.
The target staging database must already contain these same 50 active accounts;
the harness reads credentials but does not create or alter users.

## Install

Use an isolated environment; Locust is not an application runtime dependency:

```powershell
python -m venv locust-test\.venv
locust-test\.venv\Scripts\python.exe -m pip install -r locust-test\requirements.txt
```

## Run safely

Use an isolated staging copy with PostgreSQL and the mock provider enabled.
Do not run the 50-user profile against the current SQLite LAN demo. It can
create database contention. The fixed shape ramps to 50 users at the configured
spawn rate; the default run duration is three minutes and per-user waits are
15–30 seconds.

In PowerShell, enter the manager password at a secure prompt instead of placing
it in source code or a command-history entry:

```powershell
$manager = Get-Credential -Message "Enter the Locust test manager account"
$env:LOCUST_MANAGER_EMAIL = $manager.UserName
$env:LOCUST_MANAGER_PASSWORD = $manager.GetNetworkCredential().Password
$env:LOCUST_CREDENTIALS_FILE = "C:\path\to\ai-governance-main\seed_credentials.csv"
$env:LOCUST_PROVIDER = "mock"
$env:LOCUST_SPAWN_RATE = "1"
$env:LOCUST_DURATION_SECONDS = "180"
$env:LOCUST_CONFIRM_LOAD_TEST = "YES"
New-Item -ItemType Directory -Force locust-test\results | Out-Null

locust-test\.venv\Scripts\locust.exe -f locust-test\locustfile.py --headless `
  --host http://staging-host:8000 `
  --csv locust-test\results\run
```

The load shape fixes the target at exactly 50 virtual users. The `--csv` files
contain Locust request statistics; Locust reports average, median, P95/P99,
requests/second, and failures. Request names separate login, local optimization,
governance-blocked chat, and allowed AI chat by cohort/department. A separate
`governance-summary.csv` records expected versus actual ALLOW/BLOCK decisions
by cohort and real department without user identifiers, including a decision
accuracy percentage. Failed chat attempts are recorded as `HTTP_ERROR` rather
than silently omitted from that accuracy calculation.

`/ai/chat` latency is end-to-end application latency, including governance,
database work, and the selected provider. The API does not expose an internal
provider-only duration. With `mock`, it does not represent external model
latency.

### Optional external-provider run

Only run this against a controlled staging deployment after checking provider
quotas and cost. The harness uses the application's `/ai/chat` endpoint; only
prompts governed as ALLOW reach the selected provider. To opt in:

```powershell
$env:LOCUST_PROVIDER = "gemini"
$env:LOCUST_ALLOW_EXTERNAL_PROVIDER_CALLS = "YES"
```

Do not use production credentials for load testing. The harness does not
perform credential creation, alter provider settings, or change application
governance.
