from collections import Counter
import re

_PROTECTED_BLOCK = re.compile(
    r"```[\s\S]*?(?:```|$)|`[^`\n]+`|\$\$[\s\S]*?\$\$|\$(?!\s)[^$\n]+?\$|"
    r"(?<!\w)(?:[A-Za-z_]\w*|\d+(?:\.\d+)?)"
    r"(?:\s*(?:[+*/^=<>]\s*|\s+-\s+)(?:[A-Za-z_]\w*|\d+(?:\.\d+)?))+(?!\w)"
)
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,:/-]\d+)*(?:%|[A-Za-z]+)?")
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9_-]{1,}\b")
_IDENTIFIER = re.compile(r"\b(?=[A-Za-z0-9_.:/-]*\d)[A-Za-z][A-Za-z0-9_.:/-]*\b")
_RESTRICTION = re.compile(
    r"\b(?:do\s+not|must\s+not|should\s+not|cannot|can['’]t|never|without|unless|except|only|must|should|if|until|exclude)\b",
    re.IGNORECASE,
)


def _technical_acronyms(text: str) -> list[str]:
    text = re.sub(r"\b(?:hello|hi|hey)\s+AI\b", "", text, flags=re.IGNORECASE)
    return [match.upper() for match in _ACRONYM.findall(text)]


def _restriction_terms(text: str) -> list[str]:
    terms = []
    for match in _RESTRICTION.finditer(text):
        term = match.group(0).casefold()
        terms.append("do not" if term == "exclude" else term)
    return terms


def validate_optimization(original: str, optimized: str) -> tuple[bool, str]:
    if not optimized.strip():
        return False, "The optimized prompt is empty."

    original_blocks = _PROTECTED_BLOCK.findall(original)
    if original_blocks != _PROTECTED_BLOCK.findall(optimized):
        return False, "Code, inline-code, or mathematical expressions changed."

    for label, pattern in (
        ("numeric values or dates", _NUMBER.findall),
        ("technical acronyms", _technical_acronyms),
        ("identifiers", _IDENTIFIER.findall),
        ("restrictions or conditions", _restriction_terms),
    ):
        required = Counter(match.lower() for match in pattern(original))
        retained = Counter(match.lower() for match in pattern(optimized))
        if required - retained:
            return False, f"The optimization did not preserve all {label}."

    return True, "Protected content and restriction checks passed."
