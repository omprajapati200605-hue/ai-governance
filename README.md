# Company AI Governance & Monitoring Platform

1 company · 5 departments · 1 manager · 5 department heads · 50 employees · 100 clients.
Every AI prompt passes 7 checks and is ALLOWED, BLOCKED or held for REVIEW. Every decision is logged in PostgreSQL.

## 1. Quick start (Ubuntu)
```bash
unzip ai-governance.zip && cd ai-governance
chmod +x setup.sh run.sh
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
python seed.py && uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 3. The dashboard (http://127.0.0.1:8000)
Everyone: **Chat** (optimize and verify prompts before sending, see the 7 checks), **Optimization** (authorized metrics and history), **History**, **Decisions**.
Heads and manager add: **Alerts**, **Reviews** (approve/reject held prompts), **Analytics**, **Policy**. Manager also gets **Admin** (users, unlock, audit log).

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
The Chat page's **Optimize** action uses the approved Gemini model to propose a concise rewrite and a second model pass to check that it preserves the prompt's meaning. Local governance checks run first; only prompts that pass are sent to Gemini. The candidate must also pass protected-content checks. If equivalence cannot be confirmed, optimization is rejected and the original text is kept. This is a conservative check, not a formal proof of equivalence. Editing invalidates the previous verification. Optimization runs on an explicit click, not every keystroke. The chat API requires a server-issued, one-use verification token bound to the exact prompt, user, department, and provider/model; it expires after 10 minutes.

The local rule-based, extractive, and context-aware methods remain available through explicit API method selection, but are not used by the Chat page. Chat's Gemini optimization uses its `countTokens` API after local governance allows the prompt; OpenAI uses its matching local tokenizer, and unsupported providers use estimates. The assessment-only endpoint remains local and may estimate counts. Meaning-verified semantic spelling or grammar corrections are retained even without token savings, and the user must review and explicitly send them. The rewrite and equivalence-check calls' reported input/output token usage is stored and shown separately from the prompt's token savings. After an allowed chat request, the provider's reported input/output usage is displayed and recorded with the conversation; these counts cover the full request, including system instructions and prior conversation. Providers without usage metadata are marked estimated. Set `GEMINI_API_KEY` in the server environment for semantic optimization; do not paste it into chat. `OPTIMIZATION_TOKENIZER_ENCODING` can optionally select a fallback tokenizer encoding for providers without a supported exact tokenizer. LLMLingua is optional and is not installed by default.

Endpoints: `POST /optimization/assess`, `POST /optimization/optimize`, `GET /optimization/history`, and `GET /optimization/analytics`. History and analytics use existing role scope: employees see their own records, department heads their department, and managers the company. Original and optimized prompts are stored in the optimization history, so protect the database and use the authenticated endpoints.

The optimization history, verification, and model-usage tables are additive and are created by the existing SQLAlchemy startup. Existing tables and records are not rewritten.

## 8. Real AI providers
The `mock` provider works offline. For real ones, set a company-managed key before running `seed.py`, or enable the provider later in the `ai_providers` table:
```bash
export OPENAI_API_KEY=...      # or ANTHROPIC_API_KEY=...
```
The default `CLASSIFIER=semantic` uses BGE embeddings and cosine similarity to classify prompts by department domain. Set `CLASSIFIER=llm` to use an approved provider instead, or `CLASSIFIER=local` for the legacy weighted phrase scorer.

## 9. Tests
```bash
pytest -q tests                                    # SQLite, no setup
DATABASE_URL=postgresql+psycopg://... pytest -q tests   # PostgreSQL
```

## 10. Known limits
- Semantic topic classification uses predefined department examples and cosine-similarity thresholds. It does not use a fine-tuned domain model. `CLASSIFIER=llm` is available for provider-based classification, but live API behavior has not been fully tested.
- Optimization preservation checks are conservative deterministic checks, not a formal proof of semantic equivalence. Unsafe candidates are rejected; semantic corrections may be retained without token savings, and provider-specific token counts can be estimates.
- "Public internet search" is a policy flag (`allow_web`) only. Real web search has to come from your provider's search tool; it is not wired up yet.
- Not built: employee documents/knowledge base, web dashboard pages (use `/docs`), email alerts, database migrations (Alembic), rate limiting beyond the daily limit and the 5-failed-logins lock, HTTPS (put it behind nginx or Caddy).
- Only AI use through this platform is monitored. Personal ChatGPT or other accounts cannot be seen. Tell employees that their prompts are logged.
