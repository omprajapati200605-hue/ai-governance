"""Step 6: confidential-data detection (personal data, secrets, payment cards)."""
import re
def _luhn(s):
    d = [int(c) for c in re.sub(r"\D", "", s)][::-1]
    return 13 <= len(d) <= 19 and sum(x if i % 2 == 0 else (x * 2 - 9 if x * 2 > 9 else x * 2) for i, x in enumerate(d)) % 10 == 0
# (kind, severity, regex, optional validator)
PATTERNS = [
    ("private_key", "high", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), None),
    ("api_key", "high", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"), None),
    ("password", "high", re.compile(r"(?i)\b(?:password|passwd|pwd)\s*[:=]\s*\S+"), None),
    ("credit_card", "high", re.compile(r"\b(?:\d[ -]?){13,19}\b"), _luhn),
    ("national_id", "high", re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b\d{4}\s\d{4}\s\d{4}\b|\b[A-Z]{5}\d{4}[A-Z]\b"), None),   # SSN, Aadhaar, PAN
    ("email", "medium", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), None),
    ("phone", "medium", re.compile(r"(?<![\d-])(?:\+\d{1,3}[ -]?)?\d{3}[-. ]\d{3}[-. ]\d{4}\b|(?<![\d-])\+\d{1,3}[ -]?\d{5}[ -]?\d{5}\b"), None),
]
def detect(text: str):
    """Returns (findings, masked_text). Only high-severity items are masked in the stored copy."""
    findings, taken = [], []
    for kind, sev, rx, check in PATTERNS:
        for m in rx.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken): continue
            if check and not check(m.group()): continue
            taken.append((m.start(), m.end())); findings.append({"kind": kind, "severity": sev, "span": (m.start(), m.end())})
    masked = text
    for f in sorted((f for f in findings if f["severity"] == "high"), key=lambda f: -f["span"][0]):
        s, e = f["span"]; masked = masked[:s] + f"[REDACTED:{f['kind']}]" + masked[e:]
    return [{"kind": f["kind"], "severity": f["severity"]} for f in findings], masked
