from dataclasses import dataclass
import os


@dataclass(frozen=True)
class TokenCount:
    count: int
    accuracy: str
    tokenizer: str


def count_tokens(text: str, provider_kind: str | None = None, model: str | None = None) -> TokenCount:
    """Count locally; never send unchecked prompt text to a remote counting API."""
    if not text:
        return TokenCount(0, "exact", "empty")

    try:
        import tiktoken
    except ImportError:
        return TokenCount(max(1, (len(text) + 3) // 4), "estimated", "character_estimate")

    if provider_kind == "openai" and model:
        try:
            encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            pass
        else:
            return TokenCount(len(encoding.encode(text)), "exact", encoding.name)

    configured_encoding = os.getenv("OPTIMIZATION_TOKENIZER_ENCODING")
    if configured_encoding:
        try:
            encoding = tiktoken.get_encoding(configured_encoding)
        except ValueError:
            return TokenCount(max(1, (len(text) + 3) // 4), "estimated", "character_estimate")
        return TokenCount(len(encoding.encode(text)), "estimated", encoding.name)

    return TokenCount(max(1, (len(text) + 3) // 4), "estimated", "character_estimate")
