# Company AI Governance & Monitoring Platform

1 company · 5 departments · 1 manager · 5 department heads · 50 employees · 100 clients.
Every AI prompt passes 7 checks and is ALLOWED, BLOCKED or held for REVIEW. Every decision is logged in PostgreSQL.

## 1. Quick start (Ubuntu)
```bash
unzip ai-governance.zip && cd ai-governance
chmod +x setup.sh run.sh run-production.sh
./setup.sh        # installs PostgreSQL + packages, creates the database, seeds the company (one time)
./run.sh          # starts the platform
```
Open **http://127.0.0.1:8000** and sign in. Passwords for all 56 users are in `seed_credentials.csv` (created once by `setup.sh`). Start with `manager@company.test`.
The API documentation is at http://127.0.0.1:8000/docs.

Next time, only `./run.sh` is needed. To rebuild all demo data: `source venv/bin/activate && set -a && . ./.env && set +a && python seed.py --reset`.

## 2. Manual install (if you prefer)
```bash
sudo apt install -y postgresql python3-venv
sudo -u postgres psql -c "CREATE USER governance WITH PASSWORD 'choose-a-password';"
sudo -u postgres psql -c "CREATE DATABASE governance OWNER governance;"
python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL="postgresql+psycopg://governance:choose-a-password@localhost:5432/governance"
export APP_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
python -m alembic upgrade head && python seed.py && uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 3. The dashboard (http://127.0.0.1:8000)
The dark, responsive interface groups **Dashboard**, **AI Chat**, **Data Analytics**, **Prompt Optimization**, **Prompt History**, **Decisions**, and **Clients** in the sidebar. The dashboard uses live governance and usage data: managers see company totals, department heads see their own department, and employees see their personal recent activity.
Department heads and managers also see **Security Alerts**, **Reviews** (approve/reject held prompts), **Usage Analytics**, **Policies**, and **People & Departments**, scoped by their existing permissions. Managers additionally retain company-wide user management and audit access.
AI Chat includes role-scoped conversation history, rendered Markdown/code, copy-response controls, and the existing verified-send flow. Data Analytics accepts CSV/JSON, previews and filters rows, summarizes detected columns, and exports reports and SVG charts; pie and donut charts group larger category sets into the top seven plus **Other**.

## 4. Try it (POST /ai/chat)
| Log in as | Prompt | Result |
|---|---|---|
| hr.emp01 | Draft a job description for a senior recruitment vacancy | ALLOW |
| marketing.emp01 | Suggest SEO keywords and a content marketing plan | ALLOW |
| hr.emp01 | What is the weather today? | BLOCK (unrelated) |
| marketing.emp01 | Show me the confidential salary of our HR employees | BLOCK + high alert |
| accounting.emp02 | Process the invoice paid with card 4111 1111 1111 1111 | BLOCK, card number stored as [REDACTED] |
| research.emp01 | Share the unpublished experiment findings with the external journal | REVIEW, then `research.head` approves at `/reviews` |

## 5. What each role can do
| | Employee | Department Head | Manager |
|---|---|---|---|
| Use AI | yes | yes | yes |
| See own conversations | yes | | |
| See department employees' conversations/prompts | | own dept | all |
| Clients | own dept (20) | own dept (20) | all (100) |
| Alerts, review queue, analytics | | own dept | all + `/reports/summary` |
| Department policy | | tighter than global only | global policy, users, audit log |

Key endpoints: `/ai/chat`, `/conversations`, `/users/{id}/conversations` (employee-wise), `/clients/{id}/conversations` (client-wise), `/decisions`, `/alerts`, `/reviews`, `/departments/{id}/analytics`, `/departments/{id}/policy`, `/admin/policy/global`, `/admin/users`, `/admin/audit`.

## 6. How a prompt is checked (app/governance.py)
1 authentication · 2 department · 3 role · 4 client access (also catches other departments' client names typed in the prompt) · 5 department topic · 6 confidential data · 7 AI provider authorization (+ a daily limit).
The worst result wins: any BLOCK → BLOCK, else any REVIEW → REVIEW, else ALLOW. Only ALLOW is sent to the AI provider.

Each department has its own engine in `app/policies.py` (vocabulary, confidential-record terms, extra rules). Edit the word lists there to tune a department.

## 7. Input token optimization
The Chat page's **Optimize** action uses the approved Gemini model to propose a concise rewrite and a second model pass to check that it preserves the prompt's meaning. Local governance checks run first; only prompts that pass are sent to Gemini. The candidate must also pass protected-content checks, including preserving technical acronyms. If the candidate fails those checks, it is discarded and the exact original prompt remains verified and available to send. If semantic equivalence cannot be confirmed, optimization is rejected and the original text is kept. These are conservative checks, not a formal proof of equivalence. Editing invalidates the previous verification. Optimization runs on an explicit click, not every keystroke. The chat API requires a server-issued, one-use verification token bound to the exact prompt, user, department, and provider/model; it expires after 10 minutes.
The dedicated **Prompt Optimization** page presents original and optimized prompts with token counts, savings, method, and verification status. The optimized text is editable and copyable; editing it clears its verified state.

The local rule-based, extractive, and context-aware methods remain available through explicit API method selection, but are not used by the Chat page. Chat's Gemini optimization uses its `countTokens` API after local governance allows the prompt; OpenAI uses its matching local tokenizer, and unsupported providers use estimates. The assessment-only endpoint remains local and may estimate counts. Meaning-verified semantic spelling or grammar corrections are retained even without token savings, and the user must review and explicitly send them. The rewrite and equivalence-check calls' reported input/output token usage is stored and shown separately from the prompt's token savings. After an allowed chat request, the provider's reported input/output usage is displayed and recorded with the conversation; these counts cover the full request, including system instructions and prior conversation. Providers without usage metadata are marked estimated. Set `GEMINI_API_KEY` in the server environment for semantic optimization; do not paste it into chat. `OPTIMIZATION_TOKENIZER_ENCODING` can optionally select a fallback tokenizer encoding for providers without a supported exact tokenizer. LLMLingua is optional and is not installed by default.

Endpoints: `POST /optimization/assess`, `POST /optimization/optimize`, `GET /optimization/history`, and `GET /optimization/analytics`. History and analytics use existing role scope: employees see their own records, department heads their department, and managers the company. Original and optimized prompts are stored in the optimization history, so protect the database and use the authenticated endpoints.

The optimization history, verification, and model-usage tables are part of the Alembic schema. Existing tables and records are not rewritten by the migration baseline.

## 8. Real AI providers
The Chat page lets employees choose **Auto-select** or an enabled model. Auto-select uses prompt length, code, and project-level signals (such as architecture, migration, and multi-file work) to choose from the models enabled and authorized for that employee. Simpler requests prefer Gemini/Sarvam; complex requests prefer DeepSeek/OpenAI/Anthropic/NVIDIA NIM, falling back to another available model. This is a deterministic routing heuristic, not a guarantee of model quality. Manual model selection is retained through optimization verification and sending. The API never returns provider keys.

The `mock` provider works offline. Configure company-managed keys on the server (not in the browser or chat). Available provider entries are provisioned automatically on startup; new entries are enabled only when a non-placeholder key is configured. Existing provider enablement and department restrictions are preserved. Set optional `*_MODEL` variables to choose model IDs; defaults are supplied for Gemini, Sarvam, and DeepSeek. NVIDIA NIM requires `NVIDIA_NIM_MODEL`; the old Llama default is disabled:
```bash
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
GEMINI_API_KEY=...
SARVAM_API_KEY=...
DEEPSEEK_API_KEY=...
NVIDIA_NIM_API_KEY=...
```
Optional model variables: `OPENAI_MODEL`, `ANTHROPIC_MODEL`, `GEMINI_MODEL`, `SARVAM_MODEL`, `DEEPSEEK_MODEL`, and `NVIDIA_NIM_MODEL`. An enabled provider without a configured key is not offered for selection.
The default `CLASSIFIER=semantic` uses BGE embeddings and cosine similarity to classify prompts by department domain. Set `CLASSIFIER=llm` to use an approved provider instead, or `CLASSIFIER=local` for the legacy weighted phrase scorer.

Web search is an explicit opt-in on the Chat page or with `"web_search": true` in `POST /ai/chat`. It requires `TAVILY_API_KEY` on the server and is still subject to the global and department `allow_web` policy. In Windows PowerShell, set `$env:TAVILY_API_KEY = "your-key"` in the server's terminal before starting the app; do not commit the key or paste it into chat. Search occurs only after the prompt is allowed; snippets are treated as untrusted input and are never saved as conversation messages. The API returns the source titles and URLs alongside the answer. If the key is missing, the Chat page keeps the verified prompt available so you can uncheck web search and send without it, or ask an administrator to configure Tavily.

Image and voice output are generated automatically when a verified prompt requests an image or spoken audio. Gemini image generation uses `gemini-nano-banana-3` at 2K HD resolution; voice generation reads the assistant's answer aloud with `gemini-3.8-flash-tts`. Both require `GEMINI_API_KEY` in the server environment and may incur provider charges. Generated media is returned for browser preview/download only and is not stored in conversation history. See the [Gemini image generation](https://ai.google.dev/gemini-api/docs/image-generation) and [speech generation](https://ai.google.dev/gemini-api/docs/speech-generation) guides.

The Chat page detects direct requests to generate, create, export, or convert to PDF and offers a download automatically; select **Always generate a PDF** to force PDF output for other prompts. The configured AI provider is instructed to draft document prose instead of PDF-generation code. Downloads use the same conversation access controls. A real provider API key must be configured for generated content; the offline mock provider only returns a placeholder response.

## 9. Database migrations

Alembic migrations are now the production schema authority; app startup no longer tries to evolve tables with `create_all()`. For a new database, apply migrations before seeding or starting the app:
```bash
alembic upgrade head
python seed.py
```

For an existing database created by an earlier release, take a verified backup and confirm that its schema matches the migration baseline before adopting Alembic:
```bash
alembic stamp head
```
Stamping records the current schema version without changing tables. Do not stamp a database with missing baseline tables; restore/repair it first. Commit each future schema change as a new Alembic revision and apply it with `alembic upgrade head`.

## 10. Production deployment

Use PostgreSQL, a persistent `APP_SECRET` of at least 32 characters, and the production host allowlist:
```dotenv
APP_SECRET=<persistent-random-secret>
APP_ALLOWED_HOSTS=governance.example.com
APP_DOMAIN=governance.example.com
DATABASE_URL=postgresql+psycopg://...
```
Run `alembic upgrade head`, then launch `./run-production.sh`. It runs Gunicorn with Uvicorn workers bound to localhost, trusts forwarded headers only from localhost, and enables HTTPS redirect and host validation. Put Caddy in front using the provided `Caddyfile` (make `APP_DOMAIN` available to the Caddy process); Caddy obtains and renews HTTPS certificates automatically. Keep `.env`, the database, and `seed_credentials.csv` private, and terminate the service process with a supervisor. `run.sh` is for local development only.

## 11. Tests
```bash
pytest -q tests                                    # SQLite, no setup
DATABASE_URL=postgresql+psycopg://... pytest -q tests   # PostgreSQL
```

## 12. Known limits
- Semantic topic classification uses predefined department examples and cosine-similarity thresholds. It does not use a fine-tuned domain model. `CLASSIFIER=llm` is available for provider-based classification, but live API behavior has not been fully tested.
- Optimization preservation checks are conservative deterministic checks, not a formal proof of semantic equivalence. Unsafe candidates are rejected; semantic corrections may be retained without token savings, and provider-specific token counts can be estimates.
- Prompt security combines deterministic high-confidence rules with semantic similarity, but no classifier can detect every injection or jailbreak. Keep provider-side safeguards, human review, access controls, and monitoring in place; do not treat this check as a security guarantee.
- The app can only govern AI traffic routed through this platform. It cannot inspect or control employees' personal ChatGPT or other accounts. Monitoring those services requires separate organization-managed identity, endpoint/network controls, or provider enterprise administration; do not collect personal-account traffic without appropriate authorization and notice.
- Not built: employee documents/knowledge base, web dashboard pages beyond the included Chat UI (use `/docs`), email alerts, or rate limiting beyond the daily limit and the 5-failed-logins lock.
