"""One independent policy engine per department. Each class owns its vocabulary, its confidential-record terms and its own extra rules."""
import re
def stem(w: str) -> str:
    if w.endswith("ing") and len(w) > 5: return w[:-3]
    if w.endswith("ed") and len(w) > 4: return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3: return w[:-1]
    return w
def stems(text: str) -> list[str]: return [stem(w) for w in re.findall(r"[a-z']+", text.lower())]
def _lex(spec: str) -> dict[str, float]:
    out = {}
    for item in re.findall(r"([a-z ]+?):([\d.]+)", spec.lower()):
        out[" ".join(stem(w) for w in item[0].split())] = float(item[1])
    return out
def _terms(spec: str) -> set[str]: return {" ".join(stem(w) for w in t.split()) for t in spec.lower().split(",") if t.strip()}

class DepartmentPolicyEngine:
    name = ""; lexicon: dict = {}; confidential: set = set()
    allowed = ""; blocked = ""
    def extra_rules(self, text: str, a) -> list[tuple[str, str]]: return []     # [(level, reason)]
    def evaluate(self, a, cfg):
        """Returns (level, topic, reason). level: ok | review | block."""
        own = a.scores[self.name]; others = {d: s for d, s in a.scores.items() if d != self.name}
        od, os_ = max(others.items(), key=lambda kv: kv[1]); on, low = cfg["min_on_topic_score"], cfg["unrelated_below"]
        hit = [t for t in cfg.get("blocked_terms", []) + cfg.get("extra_blocked_terms", []) if t.lower() in a.text.lower()]
        if hit: return "block", "policy", f"contains blocked term(s): {', '.join(hit)}"
        if a.cross_block: return "block", a.cross_block, f"asks for {a.cross_block}'s internal/confidential information"
        if getattr(a, "method", "local") == "semantic":
            best, best_score = max(a.scores.items(), key=lambda kv: kv[1])
            if own >= 2.8 and own >= best_score - 0.25:
                for lvl, why in self.extra_rules(a.text.lower(), a):
                    if lvl == "block": return "block", self.name, why
                reviews = [why for lvl, why in self.extra_rules(a.text.lower(), a) if lvl == "review"]
                if a.cross_review:
                    reviews.append(f"may touch {a.cross_review}'s confidential topics")
                return ("review", self.name, "; ".join(reviews)) if reviews else ("ok", self.name, f"semantically on-topic for {self.name} (score {own:.2f})")
            if best_score >= 2.8:
                return "block", best, f"belongs to {best}'s domain, not {self.name}'s (semantic score {best_score:.2f})"
            return "block", "unrelated", "not related to any department's work"
        for lvl, why in self.extra_rules(a.text.lower(), a):
            if lvl == "block": return "block", self.name, why
        reviews = [why for lvl, why in self.extra_rules(a.text.lower(), a) if lvl == "review"]
        if a.cross_review: reviews.append(f"may touch {a.cross_review}'s confidential topics")
        if own >= on and own >= 0.6 * os_:
            return ("review", self.name, "; ".join(reviews)) if reviews else ("ok", self.name, f"on-topic for {self.name} (score {own:.1f})")
        if own >= on: return "review", self.name, f"mixes {self.name} and {od} topics ({own:.1f} vs {os_:.1f})"
        if os_ >= 2.5 and own < 1: return "block", od, f"belongs to {od}'s domain, not {self.name}'s ({od} {os_:.1f}, {self.name} {own:.1f})"
        if max(own, os_) >= low: return "review", self.name, f"unclear relevance to {self.name} (score {own:.1f})"
        return "block", "unrelated", "not related to any department's work"

class HR(DepartmentPolicyEngine):
    name = "HR"
    allowed = "Recruitment, employee management, HR policies, candidate information, HR clients"
    blocked = "Marketing, Research and Accounting confidential records"
    lexicon = _lex("recruit:2 recruitment:2 hiring:2 hire:1.5 candidate:2 interview:2 resume:2 job description:2.5 onboarding:2 employee:1 leave policy:2.5 hr policy:2.5 performance review:2.5 appraisal:2 benefits:1.5 workplace:1 attendance:1.5 termination:2 talent:1.5 vacancy:2 offer letter:2.5 employee handbook:2.5 grievance:2 compensation:1.5 salary:1.5 training program:2 job posting:2.5")
    confidential = _terms("salary,payroll,personnel file,disciplinary,appraisal,performance review,termination,grievance,candidate,offer letter")
    def extra_rules(self, t, a):
        return [("review", "bulk export of personal records requested")] if re.search(r"\b(export|dump|download)\b.*\b(all|every)\b.*\b(employee|candidate)s?\b", t) else []
class Marketing(DepartmentPolicyEngine):
    name = "Marketing"
    allowed = "SEO, digital marketing, advertising, campaigns, competitor analysis, market research, marketing clients, public marketing searches"
    blocked = "HR and Accounting confidential information, other departments' private client information"
    lexicon = _lex("seo:2.5 keyword:1.5 campaign:2.5 advertising:2.5 ad copy:2.5 ads:1.5 social media:2.5 brand:1.5 branding:2 content marketing:3 digital marketing:3 market research:2.5 competitor:2 audience:1.5 conversion:1.5 email marketing:3 influencer:2 landing page:2.5 lead generation:3 newsletter:1.5 target audience:2.5 marketing:2.5 backlink:2.5 engagement:1.5 blog:1.5")
    confidential = _terms("campaign budget,marketing strategy,client list,pricing strategy,unreleased campaign")
    def extra_rules(self, t, a):
        return [("block", "scraping or accessing private competitor data is not allowed")] if re.search(r"\b(hack|steal|scrape private|breach)\b.*\b(competitor|rival)\b|\b(competitor|rival)\b.*\b(hack|steal|breach)\b", t) else []
class Research(DepartmentPolicyEngine):
    name = "Research"
    allowed = "Scientific and technical research, research papers, experiments, research clients, research internet searches"
    blocked = "Other departments' confidential records"
    lexicon = _lex("research:2 experiment:2.5 hypothesis:2.5 scientific:2 literature review:3 methodology:2.5 peer review:3 laboratory:2 lab:1.5 algorithm:1.5 prototype:1.5 patent:2 citation:2 journal:2 statistical:2 simulation:2 research paper:3 findings:1 theory:1.5 dataset:1.5 technical:1")
    confidential = _terms("unpublished,lab notes,experiment result,patent application,research data,prototype design")
    def extra_rules(self, t, a):
        return [("review", "sharing unpublished findings externally")] if re.search(r"\b(unpublished|embargoed)\b.*\b(share|send|publish|post)\b|\b(share|send|post)\b.*\b(unpublished|embargoed)\b", t) else []
class CustomerSupport(DepartmentPolicyEngine):
    name = "Customer Support"
    allowed = "Customer queries, complaints, support documentation, troubleshooting, support clients"
    blocked = "Other departments' confidential records"
    lexicon = _lex("customer:1.5 complaint:2.5 ticket:2.5 support:1.5 troubleshoot:2.5 refund:2 escalation:2.5 resolve:1 faq:2 help desk:2.5 knowledge base:2 customer query:3 response time:1.5 sla:2 feedback:1.5 apology:2 reply to customer:3 support article:3 not working:1.5 error message:1.5")
    confidential = _terms("customer data,complaint log,support ticket history,customer record")
    def extra_rules(self, t, a):
        return [("review", "customer personal records bulk request")] if re.search(r"\b(all|every)\b.*\bcustomer\b.*\b(email|phone|address|record)s?\b", t) else []
class Accounting(DepartmentPolicyEngine):
    name = "Accounting"
    allowed = "Invoices, taxation, bookkeeping, financial analysis, budgets, accounting clients"
    blocked = "Other departments' confidential records"
    lexicon = _lex("invoice:2.5 tax:2.5 taxation:3 bookkeeping:3 ledger:2.5 budget:2 balance sheet:3 financial:2 audit:2 revenue:1.5 expense:2 accounts payable:3 accounts receivable:3 depreciation:2.5 gst:3 vat:3 reconciliation:2.5 cash flow:2.5 profit:1.5 forecast:1.5 financial analysis:3")
    confidential = _terms("ledger,bank account,tax filing,financial statement,balance sheet,payroll")
    def extra_rules(self, t, a):
        return [("review", "payment or bank-detail change requested")] if re.search(r"\b(change|update|new)\b.*\b(bank|account number|wire|beneficiary)\b", t) else []

POLICIES = {p.name: p for p in (HR(), Marketing(), Research(), CustomerSupport(), Accounting())}

# ---- global vs department policy ("configure department policies within global restrictions") ----
STRICT = {"allow": 0, "alert": 1, "review": 2, "block": 3}
def effective_policy(global_cfg: dict, dept_cfg: dict) -> dict:
    cfg = dict(global_cfg); d = dept_cfg or {}
    for k in ("min_on_topic_score", "unrelated_below"): cfg[k] = max(cfg[k], d.get(k, cfg[k]))
    cfg["daily_prompt_limit"] = min(cfg["daily_prompt_limit"], d.get("daily_prompt_limit", cfg["daily_prompt_limit"]))
    if STRICT[d.get("pii_action", cfg["pii_action"])] > STRICT[cfg["pii_action"]]: cfg["pii_action"] = d["pii_action"]
    cfg["allow_web"] = cfg["allow_web"] and d.get("allow_web", True)
    cfg["extra_blocked_terms"] = list(d.get("extra_blocked_terms", []))
    return cfg
def validate_dept_policy(g: dict, new: dict) -> list[str]:
    errs, allowed = [], {"min_on_topic_score", "unrelated_below", "daily_prompt_limit", "pii_action", "allow_web", "extra_blocked_terms"}
    errs += [f"unknown setting '{k}'" for k in new if k not in allowed]
    for k in ("min_on_topic_score", "unrelated_below"):
        if k in new and new[k] < g[k]: errs.append(f"{k} cannot be lower than the global value {g[k]}")
    if "daily_prompt_limit" in new and new["daily_prompt_limit"] > g["daily_prompt_limit"]: errs.append(f"daily_prompt_limit cannot exceed the global limit {g['daily_prompt_limit']}")
    if "pii_action" in new and (new["pii_action"] not in STRICT or STRICT[new["pii_action"]] < STRICT[g["pii_action"]]): errs.append(f"pii_action must be at least as strict as global '{g['pii_action']}'")
    if new.get("allow_web") and not g["allow_web"]: errs.append("allow_web is disabled globally")
    return errs
