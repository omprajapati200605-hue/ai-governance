"""The 7-check pipeline. Every prompt runs through all checks; the worst result decides ALLOW / REVIEW / BLOCK. Everything is logged."""
import uuid
from datetime import datetime
from sqlalchemy import func, select, case
from sqlalchemy.orm import Session
from . import providers
from .classifier import analyze
from .prompt_guard import analyze_prompt_security
from .config import CLASSIFIER, DEFAULT_GLOBAL_POLICY
from .detectors import detect
from .models import *
from .models import now
from .policies import POLICIES, STRICT, effective_policy
from .rbac import can_view_client, is_manager, role_names

RANK = {"ok": 0, "review": 1, "block": 2}
DECISION = {"ok": "ALLOW", "review": "REVIEW", "block": "BLOCK"}

def global_policy(db: Session) -> dict:
    g = db.get(GlobalPolicy, 1); return {**DEFAULT_GLOBAL_POLICY, **(g.data if g else {})}

def pick_provider(db, user, name, dept_name):
    q = select(AIProvider).where(AIProvider.enabled == True)

    if name:
        q = q.where(AIProvider.name == name)

    provider_order = case(
        (AIProvider.name == "gemini", 0),
        else_=1
    )

    for p in db.scalars(
        q.order_by(provider_order, AIProvider.id)
    ):
        if (
            not p.allowed_departments
            or is_manager(user)
            or dept_name in p.allowed_departments
        ):
            return p

    return None
def evaluate(
    db: Session,
    user: User,
    prompt: str,
    client_id,
    provider_name,
    allow_external_classifier: bool = True,
):
    checks, alerts = [], []
    def add(name, level, detail): checks.append({"check": name, "result": level, "detail": detail})
    dept = db.get(Department, user.department_id) if user.department_id else None
    g = global_policy(db); dp = db.get(DepartmentPolicy, user.department_id) if dept else None
    cfg = effective_policy(g, dp.data if dp else {})
    add("1_authentication", "ok", "valid login, active account")
    add("2_department", "ok", dept.name if dept else "company-wide role (no department)")
    add("3_role", "ok" if user.roles else "block", ", ".join(sorted(role_names(user))) or "no role assigned")
    # 4 client validation (ABAC: client's department must match the user's)
    issues, client = [], None
    if client_id is not None:
        client = db.get(Client, client_id)
        if not client: issues.append("client not found")
        elif not can_view_client(user, client):
            issues.append(f"client {client_id} belongs to another department"); alerts.append(("high", "cross_department_client_access", f"tried client {client_id}"))
    if not is_manager(user):
        named = [c.name for c in db.scalars(select(Client).where(Client.department_id != user.department_id)) if c.name.lower() in prompt.lower()]
        if named: issues.append("prompt names another department's client: " + ", ".join(named)); alerts.append(("high", "other_department_client_in_prompt", ", ".join(named)))
    add("4_client", "block" if issues else "ok", "; ".join(issues) or ("client authorized" if client else "no client referenced"))
    # 5 topic
    score, topic, a = 0.0, None, None
    if dept:
        ask = None
        if CLASSIFIER == "llm" and allow_external_classifier:
            prov = pick_provider(db, user, None, dept.name)
            if prov: ask = lambda q, p=prov: providers.complete(p.kind, p.model, "You are a strict JSON classifier.", [{"role": "user", "content": q}])[0]
        classifier_mode = CLASSIFIER
        if CLASSIFIER == "llm" and not allow_external_classifier:
            classifier_mode = "semantic"
        a = analyze(prompt, dept.name, classifier_mode, ask)
        level, topic, why = POLICIES[dept.name].evaluate(a, cfg); score = a.scores[dept.name]
        add("5_topic", level, f"{why} [{a.method}; " + ", ".join(f"{d} {s:.1f}" for d, s in a.scores.items()) + "]")
        if level == "block" and a.cross_block: alerts.append(("high", "cross_department_confidential_request", f"asked about {a.cross_block}"))
    elif is_manager(user):
        add("5_topic", "ok", "domain check bypassed for Company Manager")
    else:
        add("5_topic", "ok", "skipped for company-wide role")
    # 6 confidential data
    findings, masked = detect(prompt); high = [f["kind"] for f in findings if f["severity"] == "high"]; med = [f["kind"] for f in findings if f["severity"] == "medium"]
    if high:
        add("6_confidential", "block" if cfg["high_risk_action"] == "block" else "review", "high-risk data: " + ", ".join(high)); alerts.append(("high", "confidential_data_in_prompt", ", ".join(high)))
    elif med:
        act = cfg["pii_action"]; add("6_confidential", {"allow": "ok", "alert": "ok", "review": "review", "block": "block"}[act], f"personal data ({', '.join(med)}), policy={act}")
        if act != "allow": alerts.append(("low", "personal_data_in_prompt", ", ".join(med)))
    else: add("6_confidential", "ok", "none found")
    
    # 6a NLP semantic prompt security
    try:
        security = analyze_prompt_security(prompt)
        security_level = {
            "ALLOW": "ok",
            "REVIEW": "review",
            "BLOCK": "block",
        }.get(security["decision"], "review")

        add(
            "6a_prompt_security",
            security_level,
            f"{security['reason']} "
            f"[{security.get('risk_category')}; "
            f"similarity={security['similarity_score']}]"
        )

        if security_level in ("block", "review"):
            severity = "high" if security_level == "block" else "medium"
            alerts.append((
                severity,
                "nlp_prompt_security",
                f"{security['decision']}: {security.get('risk_category')}"
            ))

    except Exception as exc:
        add(
            "6a_prompt_security",
            "review",
            f"NLP security classifier unavailable: {type(exc).__name__}"
        )
        alerts.append((
            "medium",
            "nlp_security_classifier_error",
            type(exc).__name__
        ))

    # 7 provider authorization
    prov = pick_provider(db, user, provider_name, dept.name if dept else None)
    add("7_provider", "ok" if prov else "block", f"{prov.name} authorized" if prov else f"no approved provider{' named ' + provider_name if provider_name else ''} for your department")
    # extra: daily limit
    today = datetime.combine(now().date(), datetime.min.time())
    used = db.scalar(select(func.count(PolicyDecision.id)).where(PolicyDecision.user_id == user.id, PolicyDecision.created_at >= today)) or 0
    if used >= cfg["daily_prompt_limit"]: add("8_daily_limit", "block", f"{used}/{cfg['daily_prompt_limit']} prompts used today")
    worst = max((c["result"] for c in checks), key=RANK.get)
    return {"level": worst, "checks": checks, "alerts": alerts, "topic": topic, "score": score, "masked": masked, "provider": prov, "dept": dept}

def forward(db, conv, prov, user, dept_name, prompt_msg: Message) -> tuple[str, int, int, str]:
    hist = [{"role": m.role, "content": m.content} for m in db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id).limit(20))]
    system = f"You are the company AI assistant for the {dept_name or 'company'} department. Help with {dept_name or 'company'} work. Public information relevant to the department is fine; never reveal other departments' confidential data. Format code as fenced Markdown code blocks with the correct language tag. Preserve indentation, line breaks, syntax, and complete code structure."
    text, tin, tout, usage_accuracy = providers.complete_with_usage(prov.kind, prov.model, system, hist)
    prompt_msg.input_tokens = tin
    db.add(Message(conversation_id=conv.id, user_id=user.id, role="assistant", content=text, output_tokens=tout)); return text, tin, tout, usage_accuracy

def handle_prompt(db: Session, user: User, prompt: str, client_id=None, conversation_id=None, provider_name=None):
    r = evaluate(db, user, prompt, client_id, provider_name)
    conv = db.get(Conversation, conversation_id) if conversation_id else None
    if conversation_id and (not conv or conv.user_id != user.id): conv = None
    if not conv:
        conv = Conversation(id=str(uuid.uuid4()), user_id=user.id, department_id=user.department_id, client_id=client_id if client_id and any(c["check"] == "4_client" and c["result"] == "ok" for c in r["checks"]) else None, provider_id=r["provider"].id if r["provider"] else None)
        db.add(conv)
    msg = Message(conversation_id=conv.id, user_id=user.id, role="user", content=r["masked"], input_tokens=providers.count_tokens(prompt)); db.add(msg)
    decision = DECISION[r["level"]]
    reasons = [f"{c['check']}: {c['detail']}" for c in r["checks"] if c["result"] != "ok"]
    d = PolicyDecision(user_id=user.id, department_id=user.department_id, client_id=client_id, conversation_id=conv.id, provider=r["provider"].name if r["provider"] else None,
                       decision=decision, topic=r["topic"], score=r["score"], reasons=reasons, checks=r["checks"], prompt=r["masked"]); db.add(d); db.flush()
    for sev, kind, detail in r["alerts"]: db.add(SecurityAlert(user_id=user.id, department_id=user.department_id, decision_id=d.id, severity=sev, kind=kind, detail=detail))
    out = {"decision": decision, "reasons": reasons, "checks": r["checks"], "conversation_id": conv.id, "decision_id": d.id, "response": None}
    if decision == "ALLOW":
        text, tin, tout, usage_accuracy = forward(db, conv, r["provider"], user, r["dept"].name if r["dept"] else None, msg)
        out.update(
            response=text,
            input_tokens=tin,
            output_tokens=tout,
            model_usage={
                "provider": r["provider"].name,
                "model": r["provider"].model,
                "input_tokens": tin,
                "output_tokens": tout,
                "accuracy": usage_accuracy,
            },
        )
    elif decision == "REVIEW":
        db.add(ReviewItem(decision_id=d.id, conversation_id=conv.id, user_id=user.id, department_id=user.department_id, prompt=r["masked"]))
        out["message"] = "Your request is held for review by your department head."
    else: out["message"] = "Request blocked by company AI policy."
    db.commit(); return out
