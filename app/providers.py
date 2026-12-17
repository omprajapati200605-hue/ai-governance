
"""Approved AI providers: mock, OpenAI, Anthropic and Google Gemini."""

import os
import httpx

try:
    import tiktoken
    _enc = tiktoken.get_encoding("o200k_base")

    def count_tokens(t):
        return len(_enc.encode(t))
except Exception:
    def count_tokens(t):
        return max(1, (len(t) + 3) // 4)


def count_gemini_tokens(model: str, text: str) -> int:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    if not text:
        return 0

    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:countTokens",
        timeout=30,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json={"contents": [{"parts": [{"text": text}]}]},
    )
    if response.status_code >= 400:
        try:
            error = response.json().get("error", {})
            message = error.get("message", response.text)
            code = error.get("code", response.status_code)
        except ValueError:
            message = response.text
            code = response.status_code
        raise RuntimeError(f"Gemini countTokens API error {code}: {message}")

    total_tokens = response.json().get("totalTokens")
    if not isinstance(total_tokens, int):
        raise RuntimeError("Gemini countTokens returned no totalTokens value.")
    return total_tokens


def complete_with_usage(kind: str, model: str, system: str, history: list[dict]) -> tuple[str, int, int, str]:
    """Return response, input/output token counts, and whether counts were reported by the model."""

    if kind == "mock":
        last = history[-1]["content"]
        out = f"[MOCK AI] I would help with: {last[:120]}"
        return (
            out,
            sum(count_tokens(m["content"]) for m in history)
            + count_tokens(system),
            count_tokens(out),
            "estimated",
        )

    if kind == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing.")

        contents = []

        for message in history:
            role = message.get("role", "user")

            # Gemini uses "model" instead of "assistant".
            if role == "assistant":
                role = "model"

            if role not in ("user", "model"):
                continue

            contents.append({
                "role": role,
                "parts": [{"text": message["content"]}]
            })

        if not contents:
            raise RuntimeError("No valid conversation messages for Gemini.")

        response = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            timeout=60,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json"
            },
            json={
                "systemInstruction": {
                    "parts": [{"text": system}]
                },
                "contents": contents,
                "generationConfig": {
                    "maxOutputTokens": 1024
                }
            }
        )

        if response.status_code >= 400:
            try:
                error = response.json().get("error", {})
                message = error.get("message", response.text)
                code = error.get("code", response.status_code)
            except Exception:
                message = response.text
                code = response.status_code

            raise RuntimeError(
                f"Gemini API Error {code}: {message}"
            )

        data = response.json()

        candidates = data.get("candidates", [])
        if not candidates:
            raise RuntimeError(
                f"Gemini returned no response candidates: {data}"
            )

        parts = candidates[0].get("content", {}).get("parts", [])
        output = "".join(
            part.get("text", "")
            for part in parts
            if "text" in part
        )

        if not output:
            raise RuntimeError("Gemini returned an empty text response.")

        usage = data.get("usageMetadata", {})
        input_tokens = usage.get("promptTokenCount")
        output_tokens = usage.get("candidatesTokenCount")
        usage_accuracy = "reported"
        if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
            input_tokens = sum(count_tokens(m["content"]) for m in history) + count_tokens(system)
            output_tokens = count_tokens(output)
            usage_accuracy = "estimated"

        return (
            output,
            input_tokens,
            output_tokens,
            usage_accuracy,
        )

    if kind == "openai":
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is missing.")

        r = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            timeout=60,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "system", "content": system}] + history
            }
        )

        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI API Error {r.status_code}: {r.text}")

        j = r.json()
        return (
            j["choices"][0]["message"]["content"],
            j["usage"]["prompt_tokens"],
            j["usage"]["completion_tokens"],
            "reported",
        )

    if kind == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is missing.")

        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            timeout=60,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01"
            },
            json={
                "model": model,
                "max_tokens": 1024,
                "system": system,
                "messages": history
            }
        )

        r.raise_for_status()
        j = r.json()

        return (
            "".join(b.get("text", "") for b in j["content"]),
            j["usage"]["input_tokens"],
            j["usage"]["output_tokens"],
            "reported",
        )

    raise ValueError(f"Unknown provider kind: {kind}")


def complete(kind: str, model: str, system: str, history: list[dict]) -> tuple[str, int, int]:
    """Returns the response text and token counts, preserving the original API."""
    text, input_tokens, output_tokens, _ = complete_with_usage(kind, model, system, history)
    return text, input_tokens, output_tokens
