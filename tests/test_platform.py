import pytest
from fastapi.testclient import TestClient
import seed
from app.main import app
from app.db import SessionLocal
from app.models import *

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    creds = seed.run(reset=True, creds_path=str(tmp_path_factory.mktemp("c") / "c.csv"))
    c = TestClient(app)
    def login(email):
        r = c.post("/auth/login", data={"username": email, "password": creds[email]}); assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["access_token"]}
    return c, login

def chat(c, h, prompt, **kw): return c.post("/ai/chat", json={"prompt": prompt, **kw}, headers=h).json()

def test_seed_counts(env):
    db = SessionLocal()
    assert db.query(Company).count() == 1 and db.query(Department).count() == 5 and db.query(Client).count() == 100
    names = lambda r: db.query(User).join(UserRole).join(Role).filter(Role.name == r).count()
    assert (names("manager"), names("department_head"), names("employee")) == (1, 5, 50)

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
