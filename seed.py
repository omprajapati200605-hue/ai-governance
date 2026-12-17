"""Creates the tables and the demo company: 1 manager, 5 heads, 50 employees, 5 departments, 100 clients.
Run:  python seed.py          (add --reset to wipe and rebuild)   Passwords are random and saved to seed_credentials.csv"""
import csv, os, secrets, sys
from app.auth import hash_pw
from app.db import Base, SessionLocal, engine
from app.models import *
from app.client_data import dummy_client_profile
DEPTS = ["HR", "Marketing", "Research", "Customer Support", "Accounting"]
SLUG = {"HR": "hr", "Marketing": "marketing", "Research": "research", "Customer Support": "support", "Accounting": "accounting"}
FIRST = "Aarav Diya Kabir Meera Rohan Sana Vikram Isha Arjun Nisha Dev Tara Neel Anya Kian Riya Yash Zoya Om Lata".split()
LAST = "Sharma Verma Nair Iyer Khan Patel Reddy Das Mehta Joshi".split()
ADJ = "Bright Silver Northern Blue Summit Pioneer Crescent Evergreen Atlas Harbor Maple Orion Falcon Lotus Delta Zenith Coral Ember Granite Willow".split()
NOUN = {"HR": "Staffing", "Marketing": "Media", "Research": "Labs", "Customer Support": "Services", "Accounting": "Finance"}

def run(reset=False, creds_path="seed_credentials.csv"):
    if reset: Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine); db = SessionLocal()
    if db.query(Company).count(): print("Already seeded. Use --reset to rebuild."); return None
    co = Company(name="Example Company Ltd"); db.add(co); db.flush()
    roles = {n: Role(name=n) for n in ("manager", "department_head", "employee")}; db.add_all(roles.values())
    depts = {n: Department(company_id=co.id, name=n) for n in DEPTS}; db.add_all(depts.values()); db.flush()
    creds, n = [], 0
    def mk(code, name, email, role, dept):
        pw = secrets.token_urlsafe(10); u = User(company_id=co.id, department_id=dept.id if dept else None, employee_code=code, full_name=name, email=email, password_hash=hash_pw(pw)); u.roles = [roles[role]]
        db.add(u); creds.append({"email": email, "password": pw, "role": role, "department": dept.name if dept else ""})
    mk("MGR-01", "Company Manager", "manager@company.test", "manager", None)
    for d in DEPTS:
        s = SLUG[d]; mk(f"{s.upper()}-H01", f"{d} Head", f"{s}.head@company.test", "department_head", depts[d])
        for i in range(1, 11):
            n += 1; mk(f"{s.upper()}-E{i:02d}", f"{FIRST[(n * 3) % 20]} {LAST[n % 10]}", f"{s}.emp{i:02d}@company.test", "employee", depts[d])
        for i in range(20): db.add(Client(department_id=depts[d].id, name=f"{ADJ[i]} {NOUN[d]} Ltd"))
    db.flush()
    depts_by_id = {dept.id: dept for dept in depts.values()}
    for client in db.query(Client).all():
        db.add(ClientProfile(
            client_id=client.id,
            **dummy_client_profile(client.id, depts_by_id[client.department_id].name),
        ))
    db.add(GlobalPolicy(id=1, data={}))
    db.add(AIProvider(name="mock", kind="mock", model="mock-1", enabled=False, allowed_departments=[]))
    db.add(AIProvider(name="openai", kind="openai", model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), enabled=bool(os.getenv("OPENAI_API_KEY")), allowed_departments=[]))
    db.add(AIProvider(name="anthropic", kind="anthropic", model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"), enabled=bool(os.getenv("ANTHROPIC_API_KEY")), allowed_departments=[]))
    db.add(AIProvider(name="gemini", kind="gemini", model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"), enabled=bool(os.getenv("GEMINI_API_KEY")), allowed_departments=[]))
    db.commit()
    with open(creds_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["email", "password", "role", "department"]); w.writeheader(); w.writerows(creds)
    try: os.chmod(creds_path, 0o600)
    except OSError: pass
    print(f"Seeded: 1 company, {len(depts)} departments, {db.query(User).count()} users, {db.query(Client).count()} clients. Passwords in {creds_path}")
    return {c["email"]: c["password"] for c in creds}
if __name__ == "__main__": run(reset="--reset" in sys.argv)
