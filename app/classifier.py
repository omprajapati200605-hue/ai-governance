"""Step 5: contextual topic classification.
 semantic: uses BGE embeddings and cosine similarity to classify domain relevance.
 llm:      asks an approved AI provider to score the prompt (set CLASSIFIER=llm).
 The weighted-local scorer remains available as a fallback."""
import json, re
from dataclasses import dataclass, field
from functools import lru_cache
from math import sqrt
from .policies import POLICIES, stems
from .document_processor import generate_embeddings
INTERNAL = {"confidential", "private", "internal", "restricted", "secret", "proprietary", "classified", "our", "company", "employee", "staff", "colleague", "personnel"}
INTERNAL = {" ".join(stems(t)) for t in INTERNAL}
@dataclass
class Analysis:
    text: str; scores: dict; cross_block: str | None = None; cross_review: str | None = None; method: str = "local"

DEPARTMENT_EXAMPLES = {
    "HR": [
        "Recruit employees, hire candidates, and prepare job descriptions.",
        "Manage employee onboarding, leave policies, benefits, and workplace performance.",
        "Review candidate resumes, conduct interviews, and approve offer letters.",
    ],
    "Marketing": [
        "Create search engine optimization plans and content marketing campaigns.",
        "Write advertising copy, manage social media, and analyze audiences.",
        "Plan product launches, competitor research, pricing, and branding.",
    ],
    "Research": [
        "Design scientific experiments and test hypotheses.",
        "Write research papers, literature reviews, datasets, and laboratory findings.",
        "Develop prototypes, algorithms, patents, and technical publications.",
    ],
    "Customer Support": [
        "Handle customer complaints and support tickets.",
        "Troubleshoot product errors and prepare support documentation.",
        "Resolve refunds, escalation requests, FAQs, and customer feedback.",
    ],
    "Accounting": [
        "Prepare invoices, taxation documents, and bookkeeping entries.",
        "Reconcile ledgers, bank accounts, budgets, and balance sheets.",
        "Perform audits, cash flow analysis, financial forecasts, and expense reports.",
    ],
}


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sqrt(sum(x * x for x in a))
    norm_b = sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


@lru_cache(maxsize=1)
def get_department_embeddings():
    return {
        name: generate_embeddings(examples)
        for name, examples in DEPARTMENT_EXAMPLES.items()
    }


def analyze_semantic(text: str, own: str) -> Analysis:
    prompt_embedding = generate_embeddings([text])[0]
    scores = {}

    for name, reference_embeddings in get_department_embeddings().items():
        similarity = max(
            cosine_similarity(prompt_embedding, reference)
            for reference in reference_embeddings
        )
        scores[name] = round(similarity * 5.0, 4)

    a = Analysis(text, scores, method="semantic")
    lowered = text.lower()
    internal = any(word in lowered for word in (
        "confidential", "private", "internal", "restricted", "secret",
        "our", "company", "employee", "staff", "payroll",
    ))
    if internal and own:
        for name, policy in POLICIES.items():
            if name == own:
                continue
            confidential_hit = any(term in lowered for term in policy.confidential)
            if confidential_hit or scores[name] >= 3.5:
                a.cross_block = name
                break
    return a

def _score(tokens, lexicon):
    grams = set(tokens) | {f"{a} {b}" for a, b in zip(tokens, tokens[1:])} | {f"{a} {b} {c}" for a, b, c in zip(tokens, tokens[1:], tokens[2:])}
    return sum(w for term, w in lexicon.items() if term in grams)

def analyze_local(text: str, own: str) -> Analysis:
    toks = stems(text); scores = {n: _score(toks, p.lexicon) for n, p in POLICIES.items()}
    a = Analysis(text, scores); internal = bool(set(toks) & INTERNAL)
    for name, p in POLICIES.items():
        if name == own: continue
        conf_hit = _score(toks, {t: 1 for t in p.confidential}) > 0
        if scores[name] >= 1.5 and conf_hit:
            if internal: a.cross_block = name; break
            a.cross_review = a.cross_review or name
    return a

def analyze_llm(text: str, own: str, ask) -> Analysis:
    """ask(prompt)->str is a callable that uses an approved provider."""
    names = list(POLICIES)
    q = ("Classify the user prompt. Reply with JSON only: {\"scores\": {" + ", ".join(f'"{n}": 0-5' for n in names) +
         "}, \"asks_other_department_confidential\": null or one department name}. Scores = how much the prompt is about that department's work. "
         f"The user works in {own}.\nPROMPT:\n{text}")
    d = json.loads(re.search(r"\{.*\}", ask(q), re.S).group())
    flag = d.get("asks_other_department_confidential")
    return Analysis(text, {n: float(d["scores"].get(n, 0)) for n in names}, cross_block=flag if flag in names and flag != own else None, method="llm")

def analyze(text: str, own: str, mode="semantic", ask=None) -> Analysis:
    if mode == "llm" and ask:
        try: return analyze_llm(text, own, ask)
        except Exception: pass
    if mode in ("semantic", "nlp"):
        try: return analyze_semantic(text, own)
        except Exception: pass
    return analyze_local(text, own)
