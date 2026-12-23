import re


_IMAGE_KIND = r"(?:image|picture|illustration|logo|poster|graphic|visual)"
_IMAGE_REQUEST = re.compile(
    rf"\b(?:generate|create|make|draw|design|produce|render)\s+"
    rf"(?:(?:me|an?|the)\s+)*{_IMAGE_KIND}\b",
    re.IGNORECASE,
)
_NEGATED_IMAGE_REQUEST = re.compile(
    rf"\b(?:do\s+not|don't|never|no\s+need\s+to)\s+"
    rf"(?:generate|create|make|draw|design|produce|render)\b"
    rf"[\s\S]{{0,100}}\b{_IMAGE_KIND}\b",
    re.IGNORECASE,
)
_VOICE_REQUEST = re.compile(
    r"\b(?:generate|create|make|produce|record)\s+"
    r"(?:(?:me|an?|the)\s+)*(?:voice|audio|speech|narration|voiceover)\b|"
    r"\b(?:generate|create|make|produce|convert|turn)\b[\s\S]{0,80}"
    r"\b(?:text\s*[- ]?\s*to\s*[- ]?\s*speech|tts)\b|"
    r"\b(?:read|speak)\b[\s\S]{0,80}\b(?:aloud|out loud)\b|"
    r"\b(?:convert|turn)\b[\s\S]{0,100}\b(?:to|into)\s+(?:spoken\s+)?audio\b",
    re.IGNORECASE,
)
_NEGATED_VOICE_REQUEST = re.compile(
    r"\b(?:do\s+not|don't|never|no\s+need\s+to)\s+"
    r"(?:generate|create|make|produce|record|read|speak|convert|turn)\b"
    r"[\s\S]{0,120}\b(?:voice|audio|speech|narration|voiceover|aloud|out loud)\b",
    re.IGNORECASE,
)


def requests_image(prompt: str) -> bool:
    return not _NEGATED_IMAGE_REQUEST.search(prompt) and bool(
        _IMAGE_REQUEST.search(prompt)
    )


def requests_voice(prompt: str) -> bool:
    return not _NEGATED_VOICE_REQUEST.search(prompt) and bool(
        _VOICE_REQUEST.search(prompt)
    )
