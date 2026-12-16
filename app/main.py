from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, File, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
import pathlib
import csv
import io
import json
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .auth import current_user, hash_pw, make_token, verify_pw
from .config import MAX_FAILED_LOGINS
from .db import Base, engine, get_db
from .governance import forward, global_policy, handle_prompt
from .models import *
from .models import now
from .policies import effective_policy, validate_dept_policy
from .rbac import *
from .analytics_engine import (
    CHART_TYPES, build_chart, choose_columns, clean_rows,
    comparison_analysis, parse_csv, parse_json, summarize,
    trend_analysis,
)

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine); yield
app = FastAPI(title="Company AI Governance Platform", lifespan=lifespan)

def row(o, *fields): return {f: getattr(o, f) for f in fields}
def audit(db, actor, action, target="", **detail): db.add(AuditLog(actor_id=actor.id if actor else None, action=action, target=str(target), detail=detail))
def need_manager(u):
    if not is_manager(u): raise HTTPException(403, "Company Manager only")
def user_row(u): return {**row(u, "id", "employee_code", "full_name", "email", "department_id", "is_active"), "roles": sorted(role_names(u))}

@app.get("/", include_in_schema=False)
def home(): return HTMLResponse((pathlib.Path(__file__).parent.parent / "static" / "index.html").read_text())

# ---------- auth ----------
@app.post("/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == form.username))
    if u and u.failed_logins >= MAX_FAILED_LOGINS: raise HTTPException(423, "Account locked. Ask the Company Manager to unlock it.")
    if not u or not u.is_active or not verify_pw(form.password, u.password_hash):
        if u: u.failed_logins += 1
        audit(db, u, "login_failed", form.username); db.commit(); raise HTTPException(401, "Wrong email or password")
    u.failed_logins = 0; audit(db, u, "login", u.email); db.commit()
    return {"access_token": make_token(u.id), "token_type": "bearer"}
@app.get("/me")
def me(u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Department, u.department_id) if u.department_id else None
    return {**user_row(u), "department": d.name if d else None}

# ---------- AI use ----------
class ChatIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000); client_id: int | None = None; conversation_id: str | None = None; provider: str | None = None
@app.post("/ai/chat")
def chat(body: ChatIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return handle_prompt(db, u, body.prompt, body.client_id, body.conversation_id, body.provider)

# ---------- viewing: departments, users, clients ----------
@app.get("/departments")
def departments(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [row(d, "id", "name") for d in db.scalars(select(Department).order_by(Department.id)) if can_view_department(u, d.id)]
@app.get("/users")
def users(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [user_row(t) for t in db.scalars(select(User).order_by(User.id)) if can_view_user(u, t)]
@app.get("/clients")
def clients(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [row(c, "id", "name", "department_id") for c in db.scalars(select(Client).order_by(Client.id)) if can_view_client(u, c)]

# ---------- monitoring: conversations ----------
def conv_summary(db, c):
    n = db.scalar(select(func.count(Message.id)).where(Message.conversation_id == c.id)); return {**row(c, "id", "user_id", "department_id", "client_id", "created_at"), "messages": n}
@app.get("/conversations")
def conversations(user_id: int | None = None, client_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = scope_conversations(select(Conversation), u)
    if user_id: q = q.where(Conversation.user_id == user_id)
    if client_id: q = q.where(Conversation.client_id == client_id)
    return [conv_summary(db, c) for c in db.scalars(q.order_by(Conversation.created_at.desc()).limit(200))]
@app.get("/conversations/{cid}")
def conversation(cid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Conversation, cid)
    if not c or not can_view_conversation(u, c): raise HTTPException(404, "Conversation not found")
    msgs = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id))
    return {**conv_summary(db, c), "history": [row(m, "role", "content", "input_tokens", "output_tokens", "created_at") for m in msgs]}
@app.get("/users/{uid}/conversations")      # employee-wise history
def by_employee(uid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(User, uid)
    if not t or not can_view_user(u, t): raise HTTPException(404, "User not found")
    return conversations(user_id=uid, u=u, db=db)
@app.get("/clients/{cid}/conversations")    # client-wise history
def by_client(cid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Client, cid)
    if not c or not can_view_client(u, c): raise HTTPException(404, "Client not found")
    return conversations(client_id=cid, u=u, db=db)
@app.get("/decisions")
def decisions(decision: str | None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(PolicyDecision)
    if is_manager(u): pass
    elif is_head(u): q = q.where(PolicyDecision.department_id == u.department_id)
    else: q = q.where(PolicyDecision.user_id == u.id)
    if decision: q = q.where(PolicyDecision.decision == decision.upper())
    return [row(d, "id", "user_id", "department_id", "client_id", "provider", "decision", "topic", "score", "reasons", "prompt", "created_at") for d in db.scalars(q.order_by(PolicyDecision.id.desc()).limit(200))]

# ---------- alerts + review ----------
def managed(q, model, u):
    if is_manager(u): return q
    if is_head(u): return q.where(model.department_id == u.department_id)
    raise HTTPException(403, "Department Head or Company Manager only")
@app.get("/alerts")
def alerts(open_only: bool = True, u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = managed(select(SecurityAlert), SecurityAlert, u)
    if open_only: q = q.where(SecurityAlert.resolved == False)
    return [row(a, "id", "user_id", "department_id", "severity", "kind", "detail", "decision_id", "created_at") for a in db.scalars(q.order_by(SecurityAlert.id.desc()).limit(200))]
@app.post("/alerts/{aid}/resolve")
def resolve_alert(aid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.scalar(managed(select(SecurityAlert), SecurityAlert, u).where(SecurityAlert.id == aid))
    if not a: raise HTTPException(404, "Alert not found")
    a.resolved = True; audit(db, u, "alert_resolved", aid); db.commit(); return {"ok": True}
@app.get("/reviews")
def reviews(status: str = "pending", u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [row(r, "id", "user_id", "department_id", "prompt", "status", "created_at") for r in db.scalars(managed(select(ReviewItem), ReviewItem, u).where(ReviewItem.status == status).order_by(ReviewItem.id))]
class ReviewIn(BaseModel): note: str | None = None
def _review(rid, approve, body, u, db):
    r = db.scalar(managed(select(ReviewItem), ReviewItem, u).where(ReviewItem.id == rid))
    if not r: raise HTTPException(404, "Review item not found")
    if r.status != "pending": raise HTTPException(409, f"Already {r.status}")
    if r.user_id == u.id: raise HTTPException(403, "You cannot review your own request")
    r.status = "approved" if approve else "rejected"; r.reviewer_id = u.id; r.note = body.note; r.reviewed_at = now(); out = {"status": r.status}
    if approve:
        conv = db.get(Conversation, r.conversation_id); author = db.get(User, r.user_id); dept = db.get(Department, r.department_id) if r.department_id else None
        prov = db.get(AIProvider, conv.provider_id) if conv.provider_id else None
        if prov:
            msg = db.scalar(select(Message).where(Message.conversation_id == conv.id, Message.role == "user").order_by(Message.id.desc()))
            out["response"], *_ = forward(db, conv, prov, author, dept.name if dept else None, msg)
    audit(db, u, f"review_{r.status}", rid, note=body.note); db.commit(); return out
@app.post("/reviews/{rid}/approve")
def approve(rid: int, body: ReviewIn = ReviewIn(), u: User = Depends(current_user), db: Session = Depends(get_db)): return _review(rid, True, body, u, db)
@app.post("/reviews/{rid}/reject")
def reject(rid: int, body: ReviewIn = ReviewIn(), u: User = Depends(current_user), db: Session = Depends(get_db)): return _review(rid, False, body, u, db)

# ---------- analytics + reports ----------
@app.get("/departments/{did}/analytics")
def analytics(did: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not can_manage_department(u, did): raise HTTPException(403, "Not allowed for this department")
    dec = dict(db.execute(select(PolicyDecision.decision, func.count()).where(PolicyDecision.department_id == did).group_by(PolicyDecision.decision)).all())
    per_user = [{"employee_code": c, "name": n, "prompts": k} for c, n, k in db.execute(select(User.employee_code, User.full_name, func.count(PolicyDecision.id)).join(PolicyDecision, PolicyDecision.user_id == User.id).where(PolicyDecision.department_id == did).group_by(User.employee_code, User.full_name).order_by(func.count(PolicyDecision.id).desc()))]
    tin, tout = db.execute(select(func.coalesce(func.sum(Message.input_tokens), 0), func.coalesce(func.sum(Message.output_tokens), 0)).join(Conversation, Conversation.id == Message.conversation_id).where(Conversation.department_id == did)).one()
    per_day = [{"day": str(d), "prompts": k} for d, k in db.execute(select(func.date(PolicyDecision.created_at), func.count()).where(PolicyDecision.department_id == did).group_by(func.date(PolicyDecision.created_at)).order_by(func.date(PolicyDecision.created_at)))]
    return {"decisions": dec, "by_employee": per_user, "by_day": per_day, "input_tokens": tin, "output_tokens": tout,
            "open_alerts": db.scalar(select(func.count(SecurityAlert.id)).where(SecurityAlert.department_id == did, SecurityAlert.resolved == False))}
@app.get("/reports/summary")
def summary(u: User = Depends(current_user), db: Session = Depends(get_db)):
    need_manager(u); names = {d.id: d.name for d in db.scalars(select(Department))}
    dec = [{"department": names.get(i, "company"), "decision": x, "count": k} for i, x, k in db.execute(select(PolicyDecision.department_id, PolicyDecision.decision, func.count()).group_by(PolicyDecision.department_id, PolicyDecision.decision))]
    al = [{"severity": s, "count": k} for s, k in db.execute(select(SecurityAlert.severity, func.count()).where(SecurityAlert.resolved == False).group_by(SecurityAlert.severity))]
    tok = [{"department": names.get(i, "company"), "input": a, "output": b} for i, a, b in db.execute(select(Conversation.department_id, func.sum(Message.input_tokens), func.sum(Message.output_tokens)).join(Conversation, Conversation.id == Message.conversation_id).group_by(Conversation.department_id))]
    return {"decisions": dec, "open_alerts": al, "tokens": tok,
            "totals": {"departments": len(names), "employees": db.scalar(select(func.count(User.id)).join(UserRole).join(Role).where(Role.name == "employee")),
                       "clients": db.scalar(select(func.count(Client.id)))}}

class DataAnalysisIn(BaseModel):
    rows: list[dict]
    chart_type: str = "bar"
    x: str | None = None
    y: str | None = None
    group_by: str | None = None
    drop_missing: bool = True

def analyze_rows(body: DataAnalysisIn):
    cleaned, cleaning = clean_rows(body.rows, body.drop_missing)
    if not cleaned:
        raise HTTPException(422, "Dataset has no usable rows")
    x, y = choose_columns(cleaned, body.x, body.y)
    if body.chart_type not in CHART_TYPES:
        raise HTTPException(422, f"chart_type must be one of: {', '.join(sorted(CHART_TYPES))}")
    return {
        "summary": summarize(cleaned),
        "cleaning": cleaning,
        "columns": list(dict.fromkeys(key for row in cleaned for key in row)),
        "chart": build_chart(cleaned, body.chart_type, x, y, body.group_by),
        "trend": trend_analysis(cleaned, x, y),
        "comparison": comparison_analysis(cleaned, body.group_by, y),
        "cleaned_rows": cleaned,
    }

@app.post("/analytics/analyze")
def analyze_data(body: DataAnalysisIn, u: User = Depends(current_user)):
    return analyze_rows(body)

@app.post("/analytics/upload")
async def upload_data(file: UploadFile = File(...), u: User = Depends(current_user)):
    content = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_csv(content) if file.filename.lower().endswith(".csv") else parse_json(content)
    except Exception as exc:
        raise HTTPException(422, f"Could not parse dataset: {exc}")
    if not rows:
        raise HTTPException(422, "Uploaded dataset contains no rows")
    return {"filename": file.filename, "rows": rows}

@app.post("/analytics/export/csv")
def export_csv(body: DataAnalysisIn, u: User = Depends(current_user)):
    report = analyze_rows(body)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=report["columns"])
    writer.writeheader()
    writer.writerows(report["cleaned_rows"])
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="analytics-report.csv"'},
    )

@app.post("/analytics/export/json")
def export_json(body: DataAnalysisIn, u: User = Depends(current_user)):
    payload = json.dumps(analyze_rows(body), ensure_ascii=False, indent=2).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="analytics-report.json"'},
    )

# ---------- policies ----------
@app.get("/admin/policy/global")
def get_global(u: User = Depends(current_user), db: Session = Depends(get_db)): need_manager(u); return global_policy(db)
@app.put("/admin/policy/global")
def set_global(body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    need_manager(u); g = global_policy(db); bad = [k for k in body if k not in g]
    if bad: raise HTTPException(422, f"unknown setting(s): {bad}")
    obj = db.get(GlobalPolicy, 1) or GlobalPolicy(id=1, data={}); obj.data = {**g, **body}; db.add(obj); audit(db, u, "global_policy_changed", detail=body); db.commit(); return obj.data
@app.get("/departments/{did}/policy")
def get_dept_policy(did: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not can_manage_department(u, did): raise HTTPException(403, "Not allowed")
    p = db.get(DepartmentPolicy, did); return {"department_settings": p.data if p else {}, "effective": effective_policy(global_policy(db), p.data if p else {})}
@app.put("/departments/{did}/policy")
def set_dept_policy(did: int, body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not can_manage_department(u, did): raise HTTPException(403, "Not allowed")
    errs = validate_dept_policy(global_policy(db), body)
    if errs: raise HTTPException(422, errs)
    p = db.get(DepartmentPolicy, did) or DepartmentPolicy(department_id=did, data={}); p.data = body; db.add(p); audit(db, u, "department_policy_changed", did, **body); db.commit(); return p.data

# ---------- user management (manager) ----------
class NewUser(BaseModel):
    full_name: str; email: str; password: str = Field(min_length=10); role: str; department_id: int | None = None; employee_code: str
@app.post("/admin/users")
def create_user(b: NewUser, u: User = Depends(current_user), db: Session = Depends(get_db)):
    need_manager(u); role = db.scalar(select(Role).where(Role.name == b.role))
    if not role: raise HTTPException(422, "role must be manager, department_head or employee")
    if role.name != "manager" and not b.department_id: raise HTTPException(422, "department_id is required for this role")
    if db.scalar(select(User).where((User.email == b.email) | (User.employee_code == b.employee_code))): raise HTTPException(409, "email or employee_code already exists")
    n = User(company_id=u.company_id, department_id=None if role.name == "manager" else b.department_id, employee_code=b.employee_code, full_name=b.full_name, email=b.email, password_hash=hash_pw(b.password)); n.roles = [role]
    db.add(n); db.flush(); audit(db, u, "user_created", n.id, role=b.role); db.commit(); return user_row(n)
class UserPatch(BaseModel): is_active: bool | None = None; unlock: bool = False; role: str | None = None; department_id: int | None = None
@app.patch("/admin/users/{uid}")
def patch_user(uid: int, b: UserPatch, u: User = Depends(current_user), db: Session = Depends(get_db)):
    need_manager(u); t = db.get(User, uid)
    if not t: raise HTTPException(404, "User not found")
    if b.is_active is not None: t.is_active = b.is_active
    if b.unlock: t.failed_logins = 0
    if b.department_id and "manager" not in role_names(t): t.department_id = b.department_id
    if b.role:
        r = db.scalar(select(Role).where(Role.name == b.role))
        if not r: raise HTTPException(422, "unknown role")
        t.roles = [r]
    audit(db, u, "user_changed", uid, **b.model_dump(exclude_none=True)); db.commit(); return user_row(t)
@app.get("/admin/audit")
def audit_log(u: User = Depends(current_user), db: Session = Depends(get_db)):
    need_manager(u); return [row(a, "id", "actor_id", "action", "target", "detail", "created_at") for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(300))]

# ---------- NLP document upload API ----------
from .documents_api import router as documents_router
app.include_router(documents_router)
