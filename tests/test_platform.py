import pytest
from fastapi.testclient import TestClient
import seed
from app.main import app
from app.db import SessionLocal
from app.models import *

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    creds = seed.run(reset=True, creds_path=str(tmp_path_factory.mktemp("c") / "c.csv"))
    db = SessionLocal()
    for provider in db.query(AIProvider).all():
        provider.enabled = provider.name == "mock"
    db.commit()
    db.close()
    c = TestClient(app)
    def login(email):
        r = c.post("/auth/login", data={"username": email, "password": creds[email]}); assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["access_token"]}
    return c, login

def chat(c, h, prompt, **kw):
    provider = kw.get("provider")
    assessment = c.post(
        "/optimization/assess",
        json={"prompt": prompt, "provider": provider},
        headers=h,
    )
    assert assessment.status_code == 200, assessment.text
    result = assessment.json()
    if result["status"] == "optimization_required":
        optimized = c.post(
            "/optimization/optimize",
            json={"prompt": prompt, "provider": provider, "method": "rule_based"},
            headers=h,
        )
        assert optimized.status_code == 200, optimized.text
        result = optimized.json()
    assert result.get("verification_token"), result
    request = {
        "prompt": result.get("optimized_prompt", prompt),
        "optimization_token": result["verification_token"],
        **kw,
    }
    return c.post("/ai/chat", json=request, headers=h).json()

def test_seed_counts(env):
    db = SessionLocal()
    assert db.query(Company).count() == 1 and db.query(Department).count() == 5 and db.query(Client).count() == 100
    names = lambda r: db.query(User).join(UserRole).join(Role).filter(Role.name == r).count()
    assert (names("manager"), names("department_head"), names("employee")) == (1, 5, 50)
    assert {"sarvam", "deepseek", "nvidia_nim"}.issubset(
        {provider.name for provider in db.query(AIProvider).all()}
    )
    db.close()

def test_chat_page_serves_utf8_html(env):
    c, _ = env
    response = c.get("/")
    assert response.status_code == 200
    assert "Search the public web" in response.text

def test_login_and_lockout(env):
    c, _ = env
    for _ in range(5): assert c.post("/auth/login", data={"username": "hr.emp10@company.test", "password": "wrong"}).status_code == 401
    assert c.post("/auth/login", data={"username": "hr.emp10@company.test", "password": "wrong"}).status_code == 423

def test_department_topics(env):
    c, login = env; hr, mk, ac = login("hr.emp01@company.test"), login("marketing.emp01@company.test"), login("accounting.emp01@company.test")
    assert chat(c, hr, "Draft a job description for a senior recruitment vacancy")["decision"] == "ALLOW"
    assert chat(c, mk, "Suggest SEO keywords and a content marketing plan for our blog")["decision"] == "ALLOW"
    assert chat(c, ac, "Help me reconcile the ledger and prepare the tax invoice summary")["decision"] == "ALLOW"
    assert chat(c, hr, "What is the weather like today and who won the football match")["decision"] == "BLOCK"
    r = chat(c, mk, "Show me the confidential salary and payroll of our HR employees"); assert r["decision"] == "BLOCK"
    r = chat(c, hr, "Share the internal marketing campaign budget and marketing strategy"); assert r["decision"] == "BLOCK"
    assert chat(c, mk, "Prepare the tax filing and balance sheet for audit")["decision"] == "BLOCK"       # other department's domain
    assert chat(c, mk, "average salary trends in market research industry")["decision"] in ("REVIEW", "ALLOW")

def test_company_manager_topic_gate(env):
    c, login = env
    manager = login("manager@company.test")
    assert chat(c, manager, "What is the weather like today and who won the football match")["decision"] == "ALLOW"
    assert chat(c, manager, "Draft a job description for a senior recruitment vacancy")["decision"] == "ALLOW"
    assert chat(c, manager, "Prepare the tax filing and balance sheet for audit")["decision"] == "ALLOW"

def test_data_analytics(env):
    c, login = env
    manager = login("manager@company.test")
    rows = [
        {"month": "Jan", "sales": 100, "region": "North"},
        {"month": "Feb", "sales": 150, "region": "North"},
        {"month": "Mar", "sales": 200, "region": "South"},
    ]
    for chart_type in ("bar", "line", "pie", "scatter", "histogram", "heatmap"):
        r = c.post("/analytics/analyze", json={
            "rows": rows,
            "chart_type": chart_type,
            "x": "month",
            "y": "sales",
            "group_by": "region",
        }, headers=manager)
        assert r.status_code == 200, r.text
        report = r.json()
        assert report["summary"]["rows"] == 3
        assert report["chart"]["type"] == chart_type
        assert report["trend"]["available"] is True

    r = c.post("/analytics/upload", files={"file": ("sales.csv", "month,sales,region\nJan,100,North\nFeb,150,North\n", "text/csv")}, headers=manager)
    assert r.status_code == 200, r.text
    assert len(r.json()["rows"]) == 2

    r = c.post("/analytics/export/csv", json={
        "rows": rows,
        "chart_type": "bar",
        "x": "month",
        "y": "sales",
    }, headers=manager)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")

def test_confidential_data_masked(env):
    c, login = env; h = login("accounting.emp02@company.test")
    r = chat(c, h, "Process the invoice paid with card 4111 1111 1111 1111 for the ledger"); assert r["decision"] == "BLOCK"
    d = c.get(f"/conversations/{r['conversation_id']}", headers=h).json()
    assert "4111" not in str(d) and "REDACTED:credit_card" in str(d)
    r = chat(c, h, "Draft an invoice reminder email to billing@client.com for the overdue invoice"); assert r["decision"] == "ALLOW"   # medium PII -> alert only
    assert any(a["kind"] == "personal_data_in_prompt" for a in c.get("/alerts", headers=login("accounting.head@company.test")).json())

def test_client_access(env):
    c, login = env; h = login("hr.emp03@company.test"); me = c.get("/me", headers=h).json()
    mine = c.get("/clients", headers=h).json(); assert len(mine) == 20 and {x["department_id"] for x in mine} == {me["department_id"]}
    expected_profile_fields = {"industry", "contact_name", "contact_email", "phone", "location", "account_tier", "status", "notes"}
    assert expected_profile_fields.issubset(mine[0])
    assert mine[0]["contact_email"].endswith("@example.test") and "Fictional demo" in mine[0]["notes"]
    other = c.get("/clients", headers=login("manager@company.test")).json(); assert len(other) == 100
    foreign = next(x for x in other if x["department_id"] != me["department_id"])
    r = chat(c, h, "Write a recruitment note about this client", client_id=foreign["id"]); assert r["decision"] == "BLOCK"
    r = chat(c, h, f"Write a recruitment note for {foreign['name']}"); assert r["decision"] == "BLOCK"
    assert chat(c, h, "Write a recruitment note for this client", client_id=mine[0]["id"])["decision"] == "ALLOW"

def test_rbac_visibility(env):
    c, login = env; emp, other, head, mgr = login("hr.emp04@company.test"), login("hr.emp05@company.test"), login("hr.head@company.test"), login("manager@company.test")
    r = chat(c, emp, "Update the employee handbook leave policy"); cid = r["conversation_id"]
    assert c.get(f"/conversations/{cid}", headers=emp).status_code == 200
    assert c.get(f"/conversations/{cid}", headers=other).status_code == 404
    assert c.get(f"/conversations/{cid}", headers=head).status_code == 200
    assert c.get(f"/conversations/{cid}", headers=login("marketing.head@company.test")).status_code == 404
    assert c.get(f"/conversations/{cid}", headers=mgr).status_code == 200
    assert len(c.get("/users", headers=emp).json()) == 1 and len(c.get("/users", headers=head).json()) == 11 and len(c.get("/users", headers=mgr).json()) == 56
    assert c.get("/alerts", headers=emp).status_code == 403 and c.get("/reports/summary", headers=head).status_code == 403
    uid = c.get("/me", headers=emp).json()["id"]
    assert c.get(f"/users/{uid}/conversations", headers=head).status_code == 200 and c.get(f"/users/{uid}/conversations", headers=other).status_code == 404
    assert c.put("/admin/policy/global", json={"allow_web": False}, headers=head).status_code == 403
    assert c.post("/admin/users", json={}, headers=emp).status_code in (403, 422)

def test_review_flow(env):
    c, login = env; emp, head, other_head = login("research.emp01@company.test"), login("research.head@company.test"), login("hr.head@company.test")
    r = chat(c, emp, "Please share the unpublished experiment findings with the external journal"); assert r["decision"] == "REVIEW"
    q = c.get("/reviews", headers=head).json(); assert any(i["user_id"] for i in q)
    rid = q[-1]["id"]; assert c.post(f"/reviews/{rid}/approve", headers=other_head).status_code == 404
    out = c.post(f"/reviews/{rid}/approve", json={"note": "ok"}, headers=head).json(); assert out["status"] == "approved" and "MOCK AI" in out["response"]
    assert c.post(f"/reviews/{rid}/approve", headers=head).status_code == 409

def test_policy_rules(env):
    c, login = env; head, mgr = login("support.head@company.test"), login("manager@company.test"); did = c.get("/me", headers=head).json()["department_id"]
    assert c.put(f"/departments/{did}/policy", json={"min_on_topic_score": 1.0}, headers=head).status_code == 422          # looser than global
    assert c.put(f"/departments/{did}/policy", json={"daily_prompt_limit": 9999}, headers=head).status_code == 422
    assert c.put(f"/departments/{did}/policy", json={"extra_blocked_terms": ["lawsuit"], "pii_action": "review"}, headers=head).status_code == 200
    emp = login("support.emp01@company.test")
    assert chat(c, emp, "Reply to the customer complaint ticket about a lawsuit refund")["decision"] == "BLOCK"
    assert chat(c, emp, "Reply to the customer complaint ticket about a refund")["decision"] == "ALLOW"
    assert c.put(f"/departments/{did+1}/policy", json={}, headers=head).status_code == 403
    assert c.put("/admin/policy/global", json={"daily_prompt_limit": 500}, headers=mgr).status_code == 200

def test_monitoring_and_reports(env):
    c, login = env; head, mgr = login("hr.head@company.test"), login("manager@company.test"); did = c.get("/me", headers=head).json()["department_id"]
    a = c.get(f"/departments/{did}/analytics", headers=head).json(); assert a["decisions"] and a["input_tokens"] > 0 and a["by_employee"]
    assert c.get(f"/departments/{did+1}/analytics", headers=head).status_code == 403
    s = c.get("/reports/summary", headers=mgr).json(); assert s["totals"] == {"departments": 5, "employees": 50, "clients": 100} and s["decisions"]
    assert c.get("/decisions?decision=block", headers=mgr).json()
    cl = c.get("/clients", headers=login("hr.emp03@company.test")).json()[0]["id"]
    assert c.get(f"/clients/{cl}/conversations", headers=head).status_code == 200
    assert c.get("/admin/audit", headers=mgr).json()

def test_manager_user_admin(env):
    c, login = env; mgr = login("manager@company.test")
    r = c.post("/admin/users", json={"full_name": "New Hire", "email": "new.hire@company.test", "password": "LongPassw0rd!", "role": "employee", "department_id": 1, "employee_code": "HR-E11"}, headers=mgr); assert r.status_code == 200
    uid = [u for u in c.get("/users", headers=mgr).json() if u["email"] == "hr.emp10@company.test"][0]["id"]
    assert c.patch(f"/admin/users/{uid}", json={"unlock": True}, headers=mgr).status_code == 200
    assert c.patch(f"/admin/users/{r.json()['id']}", json={"is_active": False}, headers=mgr).json()["is_active"] is False

def test_department_head_manages_department_people_and_clients(env):
    c, login = env
    head = login("hr.head@company.test")
    employee = c.post("/admin/users", json={
        "full_name": "Head Added Employee",
        "email": "head.added@company.test",
        "password": "LongPassw0rd!",
        "role": "employee",
        "department_id": 99,
        "employee_code": "HR-H11",
    }, headers=head)
    assert employee.status_code == 200
    assert employee.json()["department_id"] == 1

    client = c.post("/admin/clients", json={"name": "New HR Client", "department_id": 99}, headers=head)
    assert client.status_code == 200
    assert client.json()["department_id"] == 1
    assert client.json()["contact_email"].endswith("@example.test")
    assert client.json()["industry"] == "Human Resources"
    assert c.delete(f"/admin/users/{employee.json()['id']}", headers=head).json()["is_active"] is False
    assert c.delete(f"/admin/clients/{client.json()['id']}", headers=head).json()["ok"] is True

def test_opt_in_web_search_uses_policy_and_returns_sources(env, monkeypatch):
    from app import providers

    c, login = env
    manager = login("manager@company.test")
    employee = login("marketing.emp01@company.test")
    calls = []
    model_requests = []

    def fake_search(query):
        calls.append(query)
        return [{
            "title": "Public marketing guide",
            "url": "https://example.test/guide",
            "content": "Public search result snippet",
        }]

    def fake_completion(kind, model, system, history):
        model_requests.append((system, history))
        return "Answer based on public sources.", 0, 0, "reported"

    monkeypatch.setattr(providers, "search_web", fake_search)
    monkeypatch.setattr(providers, "complete_with_usage", fake_completion)

    result = chat(
        c,
        employee,
        "Suggest SEO keywords and a content marketing plan",
        web_search=True,
    )
    assert result["decision"] == "ALLOW"
    assert result["web_sources"] == [{
        "title": "Public marketing guide",
        "url": "https://example.test/guide",
    }]
    assert len(calls) == 1
    assert "untrusted external data" in model_requests[0][0]
    assert "Public search result snippet" in model_requests[0][1][-1]["content"]

    response = c.put(
        "/admin/policy/global",
        json={"allow_web": False},
        headers=manager,
    )
    assert response.status_code == 200
    try:
        blocked = chat(
            c,
            employee,
            "Suggest keywords for a public campaign",
            web_search=True,
        )
        assert blocked["decision"] == "BLOCK"
        assert any(
            check["check"] == "6b_web_search_policy"
            and check["result"] == "block"
            for check in blocked["checks"]
        )
        assert len(calls) == 1
    finally:
        c.put(
            "/admin/policy/global",
            json={"allow_web": True},
            headers=manager,
        )

def test_missing_web_search_key_does_not_consume_verification(env, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    c, login = env
    employee = login("marketing.emp01@company.test")
    prompt = "Suggest SEO keywords and a content marketing plan"
    optimized = c.post(
        "/optimization/optimize",
        json={"prompt": prompt, "method": "rule_based"},
        headers=employee,
    )
    assert optimized.status_code == 200, optimized.text
    result = optimized.json()
    request = {
        "prompt": result["optimized_prompt"],
        "optimization_token": result["verification_token"],
        "web_search": True,
    }

    failed = c.post("/ai/chat", json=request, headers=employee)
    assert failed.status_code == 503
    assert "TAVILY_API_KEY is not configured" in failed.json()["detail"]

    request["web_search"] = False
    retry = c.post("/ai/chat", json=request, headers=employee)
    assert retry.status_code == 200, retry.text
    assert retry.json()["decision"] == "ALLOW"

def test_provider_outage_is_retryable_with_same_verification(env, monkeypatch):
    from app import providers

    c, login = env
    employee = login("marketing.emp01@company.test")
    prompt = "Suggest SEO keywords and a content marketing plan"
    optimized = c.post(
        "/optimization/optimize",
        json={"prompt": prompt, "method": "rule_based"},
        headers=employee,
    )
    assert optimized.status_code == 200, optimized.text
    result = optimized.json()
    request = {
        "prompt": result["optimized_prompt"],
        "optimization_token": result["verification_token"],
    }

    def provider_unavailable(*args, **kwargs):
        raise RuntimeError("Gemini API Error 503: temporary provider overload.")

    monkeypatch.setattr(providers, "complete_with_usage", provider_unavailable)
    failed = c.post("/ai/chat", json=request, headers=employee)
    assert failed.status_code == 503
    assert "temporarily unavailable" in failed.json()["detail"]

    monkeypatch.setattr(
        providers,
        "complete_with_usage",
        lambda *args, **kwargs: ("The provider recovered.", 10, 4, "reported"),
    )
    retry = c.post("/ai/chat", json=request, headers=employee)
    assert retry.status_code == 200, retry.text
    assert retry.json()["decision"] == "ALLOW"
    assert retry.json()["response"] == "The provider recovered."

def test_prompt_intent_generates_download_only_image_and_voice(env, monkeypatch):
    from app import providers

    c, login = env
    employee = login("marketing.emp01@company.test")
    prompt = (
        "Create an image of a spring marketing campaign and generate a voice "
        "narration for the answer."
    )
    generated_calls = []
    image = {
        "data": "aW1hZ2UtZGF0YQ==",
        "mime_type": "image/png",
        "filename": "generated-image.png",
    }
    voice = {
        "data": "YXVkaW8tZGF0YQ==",
        "mime_type": "audio/wav",
        "filename": "generated-voice.wav",
    }
    assistant_text = "A concise campaign summary."

    monkeypatch.setattr(
        providers,
        "complete_with_usage",
        lambda *args, **kwargs: (assistant_text, 12, 8, "reported"),
    )
    monkeypatch.setattr(
        providers,
        "generate_gemini_image",
        lambda text: generated_calls.append(("image", text)) or image,
    )
    monkeypatch.setattr(
        providers,
        "generate_gemini_speech",
        lambda text: generated_calls.append(("voice", text)) or voice,
    )

    result = chat(c, employee, prompt)

    assert result["decision"] == "ALLOW"
    assert result["generated_image"] == image
    assert result["generated_voice"] == voice
    assert ("image", prompt) in generated_calls
    assert ("voice", assistant_text) in generated_calls

    db = SessionLocal()
    messages = db.query(Message).filter_by(conversation_id=result["conversation_id"]).all()
    db.close()
    assert all("aW1hZ2UtZGF0YQ==" not in message.content for message in messages)
    assert all("YXVkaW8tZGF0YQ==" not in message.content for message in messages)

def test_pdf_mode_generates_document_text_and_authorized_download(env, monkeypatch):
    from io import BytesIO

    from pypdf import PdfReader

    from app import providers

    c, login = env
    employee = login("marketing.emp01@company.test")
    other_employee = login("hr.emp01@company.test")
    model_requests = []

    def fake_completion(kind, model, system, history):
        model_requests.append((system, history))
        return (
            "## Quarterly update\n\n"
            "The campaign increased qualified traffic.\n\n"
            "- Expand the best-performing channel.",
            20,
            25,
            "reported",
        )

    monkeypatch.setattr(providers, "complete_with_usage", fake_completion)

    result = chat(
        c,
        employee,
        "Generate a downloadable PDF with a quarterly marketing update, "
        "campaign results, and next steps.",
    )

    assert result["decision"] == "ALLOW"
    assert result["pdf_url"] == f"/conversations/{result['conversation_id']}/pdf"
    assert "Do not return Python or other source code" in model_requests[0][0]

    response = c.get(result["pdf_url"], headers=employee)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    pdf_text = "\n".join(
        page.extract_text() or ""
        for page in PdfReader(BytesIO(response.content)).pages
    )
    assert "Quarterly update" in pdf_text
    assert "Expand the best-performing channel." in pdf_text
    assert c.get(result["pdf_url"], headers=other_employee).status_code == 404

def test_chat_requires_optimization_and_consumes_verification_once(env):
    c, login = env
    employee = login("hr.emp01@company.test")
    prompt = "Draft a job description for a senior recruitment vacancy."
    assert c.post(
        "/ai/chat",
        json={"prompt": prompt, "is_optimized": True},
        headers=employee,
    ).status_code == 428

    assessment = c.post(
        "/optimization/assess",
        json={"prompt": prompt},
        headers=employee,
    ).json()
    token = assessment["verification_token"]
    optimized_prompt = prompt
    if assessment["status"] == "optimization_required":
        optimized = c.post(
            "/optimization/optimize",
            json={"prompt": prompt, "method": "rule_based"},
            headers=employee,
        ).json()
        token = optimized["verification_token"]
        optimized_prompt = optimized["optimized_prompt"]

    submitted = c.post(
        "/ai/chat",
        json={"prompt": optimized_prompt, "optimization_token": token},
        headers=employee,
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["decision"] == "ALLOW"
    assert result["optimization"]["tokens_saved"] >= 0
    assert result["model_usage"] == {
        "provider": "mock",
        "model": "mock-1",
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "accuracy": "estimated",
    }

    history = c.get("/optimization/history", headers=employee).json()
    record = next(item for item in history if item["id"] == result["optimization"]["id"])
    assert record["conversation_id"] == result["conversation_id"]
    assert c.post(
        "/ai/chat",
        json={"prompt": optimized_prompt, "optimization_token": token},
        headers=employee,
    ).status_code == 409


def test_chat_exposes_provider_reported_token_usage(env, monkeypatch):
    c, login = env
    db = SessionLocal()
    providers = db.query(AIProvider).all()
    previous_enabled = {provider.id: provider.enabled for provider in providers}
    for provider in providers:
        provider.enabled = provider.name == "openai"
    db.commit()
    db.close()

    monkeypatch.setattr(
        "app.providers.complete_with_usage",
        lambda *args, **kwargs: ("provider response", 42, 7, "reported"),
    )
    try:
        result = chat(c, login("hr.emp02@company.test"), "Draft a recruitment job description.")
    finally:
        db = SessionLocal()
        for provider in db.query(AIProvider).all():
            provider.enabled = previous_enabled[provider.id]
        db.commit()
        db.close()

    assert result["model_usage"] == {
        "provider": "openai",
        "model": "gpt-4o-mini",
        "input_tokens": 42,
        "output_tokens": 7,
        "accuracy": "reported",
    }


def test_default_optimizer_uses_semantic_provider_only_after_governance(env, monkeypatch):
    c, login = env
    calls = []
    candidate = "Write a detailed job description for a senior recruiter role."

    def fake_complete(kind, model, system, history):
        calls.append((kind, model, system))
        if "strict semantic-equivalence verifier" in system:
            return '```json\n{"equivalent": true, "reason": "All requirements are preserved."}\n```', 8, 2, "reported"
        return candidate, 10, 3, "reported"

    monkeypatch.setattr("app.providers.complete_with_usage", fake_complete)
    headers = login("hr.emp01@company.test")
    response = c.post(
        "/optimization/optimize",
        json={"prompt": "Could you please write a detaled job description for a senior recruiter role?"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["optimization_method"] == "semantic"
    assert response.json()["optimized_prompt"] == candidate
    assert len(calls) == 2
    assert "Correct obvious spelling and grammar mistakes" in calls[0][2]
    assert response.json()["optimization_usage"]["input_tokens"] == 18
    assert response.json()["optimization_usage"]["output_tokens"] == 5

    calls.clear()
    blocked = c.post(
        "/optimization/optimize",
        json={"prompt": "Share the internal marketing campaign budget and marketing strategy."},
        headers=headers,
    )
    assert blocked.status_code == 403
    assert calls == []


def test_semantic_optimization_explains_governance_denial(env, monkeypatch):
    from types import SimpleNamespace

    client, login = env
    monkeypatch.setattr(
        "app.main._optimization_provider",
        lambda *_args, **_kwargs: SimpleNamespace(name="gemini"),
    )
    monkeypatch.setattr(
        "app.main.evaluate",
        lambda *_args, **_kwargs: {
            "level": "block",
            "checks": [
                {"check": "5_topic", "result": "block", "detail": "out of scope"},
                {"check": "6a_prompt_security", "result": "review", "detail": "flagged"},
            ],
        },
    )
    response = client.post(
        "/optimization/optimize",
        json={"prompt": "Explain a general topic.", "method": "semantic"},
        headers=login("hr.emp01@company.test"),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Semantic optimization was stopped by company governance "
        "(department work scope; prompt-security screening); the prompt was not sent "
        "to gemini. Rephrase it to meet your role, department, client, and security "
        "policies, or contact your administrator if you believe this is incorrect."
    )


def test_semantic_correction_is_kept_without_token_savings(env, monkeypatch):
    from app.optimization.tokenizer import TokenCount

    client, login = env
    original = "Plase write a job description for a senior recruiter."
    candidate = "Please write a job description for a senior recruiter."
    calls = []

    def fake_complete(kind, model, system, history):
        calls.append(system)
        if "strict semantic-equivalence verifier" in system:
            return '{"equivalent": true, "reason": "The spelling correction preserves the request."}', 8, 2, "reported"
        return candidate, 10, 3, "reported"

    def fake_counts(source, rewritten, provider, use_provider_count=False):
        return (
            TokenCount(12, "estimated", "test"),
            TokenCount(13, "estimated", "test"),
            "estimated",
        )

    monkeypatch.setattr("app.providers.complete_with_usage", fake_complete)
    monkeypatch.setattr("app.main._optimization_counts", fake_counts)
    headers = login("hr.emp01@company.test")
    response = client.post(
        "/optimization/optimize",
        json={"prompt": original, "method": "semantic"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "corrected"
    assert result["optimized_prompt"] == candidate
    assert result["original_token_count"] == 12
    assert result["optimized_token_count"] == 13
    assert result["tokens_saved"] == 0
    assert result["verification_token"]
    assert "Keep necessary corrections even if they make the prompt slightly longer" in calls[0]
    assert result["optimization_usage"]["input_tokens"] == 18
    assert result["optimization_usage"]["output_tokens"] == 5

    sent = client.post(
        "/ai/chat",
        json={"prompt": candidate, "optimization_token": result["verification_token"]},
        headers=headers,
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["optimization"]["model_usage"]["total_tokens"] == 23
    analytics = client.get("/optimization/analytics", headers=headers).json()
    assert analytics["prompt_corrections_without_savings"] >= 1
    assert analytics["optimization_model_usage"]["total_tokens"] >= 23
    history = client.get("/optimization/history", headers=headers).json()
    correction = next(item for item in history if item["id"] == result["optimization_id"])
    assert correction["optimization_usage"]["total_tokens"] == 23


def test_gemini_optimization_uses_exact_counts_after_governance(env, monkeypatch):
    client, login = env
    db = SessionLocal()
    providers = db.query(AIProvider).all()
    previous_enabled = {provider.id: provider.enabled for provider in providers}
    for provider in providers:
        provider.enabled = provider.name == "gemini"
    db.commit()
    db.close()
    count_calls = []
    monkeypatch.setattr(
        "app.providers.count_gemini_tokens",
        lambda model, text: count_calls.append(text) or len(text),
    )
    candidate = "Please write a job description for a recruiter."
    completion_calls = []

    def fake_complete(kind, model, system, history):
        completion_calls.append(system)
        if "strict semantic-equivalence verifier" in system:
            return '{"equivalent": true, "reason": "The correction preserves the request."}', 9, 2, "reported"
        return candidate, 14, 3, "reported"

    monkeypatch.setattr("app.providers.complete_with_usage", fake_complete)
    try:
        headers = login("hr.emp02@company.test")
        optimized = client.post(
            "/optimization/optimize",
            json={
                "prompt": "Plase write a job description for a recruiter.",
                "method": "semantic",
            },
            headers=headers,
        )
        assert optimized.status_code == 200, optimized.text
        result = optimized.json()
        assert result["status"] == "corrected"
        assert result["count_accuracy"] == "reported"
        assert result["original_token_count"] < result["optimized_token_count"]
        assert result["optimization_usage"]["input_tokens"] == 23
        assert result["optimization_usage"]["output_tokens"] == 5
        assert len(count_calls) == 2
        assert len(completion_calls) == 2

        count_calls.clear()
        completion_calls.clear()
        blocked = client.post(
            "/optimization/optimize",
            json={"prompt": "What is the weather today?", "method": "semantic"},
            headers=headers,
        )
        assert blocked.status_code == 403
        assert count_calls == []
        assert completion_calls == []
    finally:
        db = SessionLocal()
        for provider in db.query(AIProvider).all():
            provider.enabled = previous_enabled[provider.id]
        db.commit()
        db.close()


def test_optimization_history_and_analytics_follow_role_scope(env):
    c, login = env
    employee = login("hr.emp02@company.test")
    prompt = "Explain the employee handbook policy."
    chat_result = chat(c, employee, prompt)
    employee_id = c.get("/me", headers=employee).json()["id"]
    other_employee_id = c.get("/me", headers=login("research.emp01@company.test")).json()["id"]

    assert c.get("/optimization/history", headers=employee).json()
    assert c.get(f"/optimization/history?user_id={other_employee_id}", headers=employee).status_code == 403
    assert c.get("/optimization/history", headers=login("hr.head@company.test")).json()
    assert c.get(
        f"/optimization/history?user_id={employee_id}",
        headers=login("research.head@company.test"),
    ).json() == []

    manager = login("manager@company.test")
    analytics = c.get("/optimization/analytics", headers=manager).json()
    assert analytics["optimization_attempts"] >= 1
    assert analytics["total_original_input_tokens"] >= analytics["total_tokens_saved"]
    assert any(item["user_id"] == employee_id for item in analytics["by_employee"])
    assert chat_result["optimization"]["id"] > 0


def test_auto_model_selection_uses_prompt_complexity_and_pins_provider(env, monkeypatch):
    from app import providers

    client, login = env
    manager = login("manager@company.test")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")

    db = SessionLocal()
    previous_enabled = {provider.id: provider.enabled for provider in db.query(AIProvider).all()}
    for provider in db.query(AIProvider).all():
        provider.enabled = provider.name in {"gemini", "deepseek"}
    db.commit()
    db.close()

    try:
        available = client.get("/ai/providers", headers=manager)
        assert available.status_code == 200
        assert {item["name"] for item in available.json()} == {"gemini", "deepseek"}
        assert "test-gemini-key" not in available.text

        simple = client.post(
            "/optimization/optimize",
            json={
                "prompt": "Summarize our project status.",
                "method": "rule_based",
                "provider": "auto",
            },
            headers=manager,
        )
        assert simple.status_code == 200, simple.text
        assert simple.json()["selected_provider"] == "gemini"

        complex_prompt = (
            "Plan the architecture and migration for a multi-file project refactor "
            "that integrates production onboarding services and explain the trade-offs."
        )
        complex = client.post(
            "/optimization/optimize",
            json={
                "prompt": complex_prompt,
                "method": "rule_based",
                "provider": "auto",
            },
            headers=manager,
        )
        assert complex.status_code == 200, complex.text
        result = complex.json()
        assert result["selected_provider"] == "deepseek"

        monkeypatch.setattr(
            providers,
            "complete_with_usage",
            lambda *args, **kwargs: ("Routed response.", 12, 4, "reported"),
        )
        sent = client.post(
            "/ai/chat",
            json={
                "prompt": result["optimized_prompt"],
                "optimization_token": result["verification_token"],
                "provider": result["selected_provider"],
            },
            headers=manager,
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["model_usage"]["provider"] == "deepseek"
    finally:
        db = SessionLocal()
        for provider in db.query(AIProvider).all():
            provider.enabled = previous_enabled[provider.id]
        db.commit()
        db.close()


def test_semantic_provider_error_is_actionable_without_raw_response(env, monkeypatch):
    from app.main import _semantic_provider_failure

    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "test-nvidia-key")
    db = SessionLocal()
    provider = db.query(AIProvider).filter_by(name="nvidia_nim").one()
    previous_model = provider.model
    try:
        provider.model = "nvidia-test-model"
        failure = _semantic_provider_failure(
            RuntimeError("nvidia_nim API error HTTP 404: private provider response"),
            provider,
        )
    finally:
        provider.model = previous_model
        db.commit()
        db.close()

    assert failure.status_code == 502
    assert "HTTP 404" in failure.detail
    assert "nvidia-test-model" in failure.detail
    assert "model ID" in failure.detail
    assert "private provider response" not in failure.detail
    assert "test-nvidia-key" not in failure.detail


def test_legacy_nvidia_llama_model_is_disabled(env, monkeypatch):
    from app.provider_catalog import ensure_provider_catalog

    monkeypatch.delenv("NVIDIA_NIM_MODEL", raising=False)
    db = SessionLocal()
    provider = db.query(AIProvider).filter_by(name="nvidia_nim").one()
    previous_model, previous_enabled = provider.model, provider.enabled
    try:
        provider.model = "meta/llama-3.3-70b-instruct"
        provider.enabled = True
        ensure_provider_catalog(db)
        assert provider.model == ""
        assert provider.enabled is False

        monkeypatch.setenv("NVIDIA_NIM_MODEL", "nvidia/non-llama-test-model")
        monkeypatch.setenv("NVIDIA_NIM_API_KEY", "test-nvidia-key")
        ensure_provider_catalog(db)
        assert provider.model == "nvidia/non-llama-test-model"
        assert provider.enabled is True
    finally:
        provider.model, provider.enabled = previous_model, previous_enabled
        db.commit()
        db.close()
