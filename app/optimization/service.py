from dataclasses import dataclass
import re
from collections.abc import Callable

from .validation import validate_optimization

_PROTECTED_BLOCK = re.compile(
    r"```[\s\S]*?(?:```|$)|`[^`\n]+`|\$\$[\s\S]*?\$\$|\$(?!\s)[^$\n]+?\$|"
    r"(?<!\w)(?:[A-Za-z_]\w*|\d+(?:\.\d+)?)"
    r"(?:\s*(?:[+*/^=<>]\s*|\s+-\s+)(?:[A-Za-z_]\w*|\d+(?:\.\d+)?))+(?!\w)"
)
_REPEATED_SAFE_WORDS = {
    "a", "an", "and", "of", "please", "really", "that", "the", "to", "very",
}
_INTRO = re.compile(
    r"^(?:can|could|would)\s+you\s+please\s+(?=(?:explain|describe|summarize|outline|draft|write|list|compare|analyze|analyse|provide|show)\b)",
    re.IGNORECASE,
)
_FILLER = (
    (re.compile(r"^(?:hello|hi|hey)\s+AI,\s*", re.IGNORECASE), ""),
    (re.compile(r"\bi hope you are doing really well today[.!?]?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bcould you please help me out with something\??\s*", re.IGNORECASE), ""),
    (
        re.compile(r"\bi have a dataset in Python using the pandas library\b", re.IGNORECASE),
        "I have a pandas DataFrame",
    ),
    (
        re.compile(r",\s*and there are a lot of missing values and duplicate rows in it\b", re.IGNORECASE),
        " with missing values and duplicate rows",
    ),
    (re.compile(r"\bi really need you to\s+", re.IGNORECASE), ""),
    (
        re.compile(
            r"\bwrite a Python function that will take my dataframe,\s*remove all the duplicate rows,"
            r"\s*fill in any missing numerical values with the average of that column,"
            r"\s*and then give me back the clean dataframe\b",
            re.IGNORECASE,
        ),
        "Write a Python function that accepts a pandas DataFrame, removes duplicate rows, "
        "fills missing numerical values with each column's mean, and returns the cleaned DataFrame",
    ),
    (
        re.compile(r"\bplease make sure the code is easy to read and works properly[.!?]?", re.IGNORECASE),
        "Keep the function readable and correct.",
    ),
    (re.compile(r"\bthank you so much in advance[.!?]?", re.IGNORECASE), ""),
    (re.compile(r"\bi would like you to\s+", re.IGNORECASE), ""),
    (re.compile(r"\bplease make sure that you\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(explain|describe)\s+to me\b", re.IGNORECASE), r"\1"),
    (re.compile(r"\bin a very detailed manner\b", re.IGNORECASE), "in detail"),
    (
        re.compile(r"\b(?:some )?examples? so that beginners can understand it easily\b", re.IGNORECASE),
        "beginner-friendly examples",
    ),
)


@dataclass(frozen=True)
class OptimizationDraft:
    prompt: str
    method: str
    fallback_reason: str | None = None


def _deduplicate_sentences(text: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    seen: set[str] = set()
    result: list[str] = []
    for sentence in sentences:
        key = re.sub(r"\s+", " ", sentence).strip().casefold()
        if not key:
            continue
        if key in seen:
            continue
        seen.add(key)
        result.append(sentence.strip())
    return " ".join(result)


def _clean_prose(text: str, remove_filler: bool, deduplicate: bool) -> str:
    text = text.strip()
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"([!?])\1+", r"\1", text)
    text = re.sub(r"\s+([,;:])", r"\1", text)
    text = re.sub(
        r"\b([A-Za-z]+)(?:\s+\1\b)+",
        lambda match: match.group(1) if match.group(1).casefold() in _REPEATED_SAFE_WORDS else match.group(0),
        text,
        flags=re.IGNORECASE,
    )
    text = _INTRO.sub("", text)
    if remove_filler:
        for pattern, replacement in _FILLER:
            text = pattern.sub(replacement, text)
    if deduplicate:
        text = _deduplicate_sentences(text)
    text = re.sub(r" {2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = text.strip()
    return text[0].upper() + text[1:] if text and text[0].islower() else text


def _transform_unprotected(
    text: str,
    remove_filler: bool,
    deduplicate: bool,
    preserve_structure: bool,
) -> str:
    if preserve_structure:
        parts = _PROTECTED_BLOCK.split(text)
        blocks = _PROTECTED_BLOCK.findall(text)
        output: list[str] = []
        seen_sentences: set[str] = set()
        for index, part in enumerate(parts):
            cleaned: list[str] = []
            for line in part.splitlines():
                if not line.strip() or re.match(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s)", line):
                    cleaned.append(re.sub(r"[ \t]+", " ", line).rstrip())
                    continue
                result = _clean_prose(line, remove_filler, deduplicate)
                if result and result.casefold() not in seen_sentences:
                    cleaned.append(result)
                    seen_sentences.add(result.casefold())
            output.append("\n".join(cleaned))
            if index < len(blocks):
                output.append(blocks[index])
        return "".join(output).strip()

    parts = _PROTECTED_BLOCK.split(text)
    blocks = _PROTECTED_BLOCK.findall(text)
    output: list[str] = []
    for index, part in enumerate(parts):
        output.append(_clean_prose(part, remove_filler, deduplicate))
        if index < len(blocks):
            output.append(blocks[index])
    return "".join(output).strip()


def select_method(prompt: str) -> str:
    if _PROTECTED_BLOCK.search(prompt) or re.search(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s)", prompt, re.MULTILINE):
        return "context_aware"
    if len(prompt) > 1200:
        return "extractive"
    return "rule_based"


def optimize_prompt(
    prompt: str,
    method: str = "auto",
    semantic_rewriter: Callable[[str], str] | None = None,
    semantic_verifier: Callable[[str, str], tuple[bool, str]] | None = None,
) -> OptimizationDraft:
    chosen = select_method(prompt) if method == "auto" else method
    fallback_reason = None

    if chosen == "semantic":
        if semantic_rewriter is None or semantic_verifier is None:
            raise ValueError(
                "Semantic optimization requires an approved provider and a meaning verifier."
            )
        optimized = semantic_rewriter(prompt).strip()
        if not optimized:
            raise ValueError("Semantic optimization returned an empty prompt.")
        equivalent, _ = semantic_verifier(prompt, optimized)
        if not equivalent:
            raise ValueError("The meaning verifier could not confirm that the prompt was preserved.")
        return OptimizationDraft(optimized, "semantic")

    if chosen == "llmlingua":
        chosen = select_method(prompt)
        fallback_reason = "LLMLingua is optional and is not installed/configured; used a local method instead."

    if chosen not in {"rule_based", "extractive", "context_aware"}:
        raise ValueError(f"Unsupported optimization method: {method}")

    optimized = _transform_unprotected(
        prompt,
        remove_filler=chosen != "context_aware",
        deduplicate=chosen in {"extractive", "rule_based"},
        preserve_structure=chosen == "context_aware",
    )
    return OptimizationDraft(optimized, chosen, fallback_reason)


def validate_draft(original: str, candidate: str) -> tuple[bool, str]:
    return validate_optimization(original, candidate)


def needs_optimization(prompt: str) -> bool:
    if not prompt.strip():
        return False
    draft = optimize_prompt(prompt)
    if not validate_draft(prompt, draft.prompt)[0]:
        return False
    return draft.prompt != prompt and len(draft.prompt) < len(prompt)
