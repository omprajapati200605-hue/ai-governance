
"""AI provider integrations for the Enterprise AI Governance Platform.

Supported LLM providers:
- mock
- openai
- gemini
- sarvam
- deepseek
- nvidia

Web search:
- Tavily
"""

import base64
import os

import httpx


class WebSearchError(RuntimeError):
    """Raised when the web search provider fails."""


# ---------------------------------------------------------------------
# GEMINI MEDIA CONFIGURATION
# ---------------------------------------------------------------------

GEMINI_IMAGE_MODEL = "gemini-nano-banana-3"
GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"

MAX_GENERATED_MEDIA_BYTES = 20 * 1024 * 1024


# ---------------------------------------------------------------------
# PROVIDER CONFIGURATION
# ---------------------------------------------------------------------

PROVIDER_CONFIG = {
    "openai": {
        "api_key_env": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
    },
    "sarvam": {
        "api_key_env": "SARVAM_API_KEY",
        "base_url": "https://api.sarvam.ai/v2",
    },
    "deepseek": {
        "api_key_env": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com",
    },
    "nvidia": {
        "api_key_env": "NVIDIA_NIM_API_KEY",
        "base_url": "https://integrate.api.nvidia.com/v1",
    },
}


# ---------------------------------------------------------------------
# COMMON TOKEN COUNTING
# ---------------------------------------------------------------------

try:
    import tiktoken

    _enc = tiktoken.get_encoding("o200k_base")

    def count_tokens(text: str) -> int:
        """Estimate token count using the o200k_base tokenizer."""
        return len(_enc.encode(text or ""))

except Exception:

    def count_tokens(text: str) -> int:
        """Fallback token estimate."""
        if not text:
            return 0
        return max(1, (len(text) + 3) // 4)


# ---------------------------------------------------------------------
# GEMINI INTERACTIONS
# ---------------------------------------------------------------------

def _gemini_interaction(
    model: str,
    payload: dict,
    api_revision: str | None = None,
) -> dict:

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    if api_revision:
        headers["Api-Revision"] = api_revision

    try:
        response = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            timeout=120,
            headers=headers,
            json={"model": model, **payload},
        )
    except httpx.HTTPError as exc:
        raise RuntimeError(
            "Gemini media generation request failed."
        ) from exc

    if response.status_code >= 400:
        raise RuntimeError(
            f"Gemini media generation returned HTTP "
            f"{response.status_code}: {response.text[:1000]}"
        )

    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "Gemini media generation returned invalid JSON."
        ) from exc

    if not isinstance(result, dict):
        raise RuntimeError(
            "Gemini media generation returned an invalid response."
        )

    return result


def _interaction_output(
    response: dict,
    output_type: str,
    default_mime_type: str,
) -> tuple[bytes, str]:

    output = response.get(f"output_{output_type}")

    if isinstance(output, dict):
        candidates = [output]
    else:
        candidates = []

        steps = response.get("steps", [])

        if not isinstance(steps, list):
            steps = []

        for step in steps:

            if (
                not isinstance(step, dict)
                or step.get("type") != "model_output"
            ):
                continue

            content = step.get("content", [])

            if isinstance(content, list):
                candidates.extend(
                    item
                    for item in content
                    if (
                        isinstance(item, dict)
                        and item.get("type") == output_type
                    )
                )

    for candidate in reversed(candidates):

        data = candidate.get("data")

        if not isinstance(data, str):
            continue

        try:
            media = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise RuntimeError(
                "Gemini returned invalid encoded media."
            ) from exc

        if not media or len(media) > MAX_GENERATED_MEDIA_BYTES:
            raise RuntimeError(
                "Gemini returned empty or oversized media."
            )

        mime_type = candidate.get("mime_type", default_mime_type)

        if not isinstance(mime_type, str):
            raise RuntimeError(
                "Gemini returned an invalid media type."
            )

        return media, mime_type

    raise RuntimeError(
        f"Gemini returned no {output_type} output."
    )


def generate_gemini_image(prompt: str) -> dict[str, str]:

    if not prompt or not prompt.strip():
        raise RuntimeError("Image prompt cannot be empty.")

    response = _gemini_interaction(
        GEMINI_IMAGE_MODEL,
        {
            "input": [
                {
                    "type": "text",
                    "text": prompt,
                }
            ],
            "response_format": {
                "type": "image",
                "image_size": "2K",
            },
        },
        api_revision="2026-05-20",
    )

    image, mime_type = _interaction_output(
        response,
        "image",
        "image/png",
    )

    if mime_type not in {
        "image/png",
        "image/jpeg",
        "image/webp",
    }:
        raise RuntimeError(
            "Gemini returned an unsupported image format."
        )

    extension = {
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/webp": "webp",
    }[mime_type]

    return {
        "data": base64.b64encode(image).decode("ascii"),
        "mime_type": mime_type,
        "filename": f"generated-image.{extension}",
    }


def generate_gemini_speech(text: str) -> dict[str, str]:

    if not text or not text.strip():
        raise RuntimeError(
            "There is no assistant response to read aloud."
        )

    if len(text) > 8000:
        raise RuntimeError(
            "The assistant response is too long for voice generation."
        )

    response = _gemini_interaction(
        GEMINI_TTS_MODEL,
        {
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": (
                                        "clear, natural, and professional"
                                    ),
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {
                "type": "audio",
            },
            "generation_config": {
                "speech_config": [
                    {
                        "voice": "Kore",
                    }
                ]
            },
        },
    )

    audio, mime_type = _interaction_output(
        response,
        "audio",
        "audio/wav",
    )

    if mime_type != "audio/wav":
        raise RuntimeError(
            "Gemini returned an unsupported audio format."
        )

    return {
        "data": base64.b64encode(audio).decode("ascii"),
        "mime_type": mime_type,
        "filename": "generated-voice.wav",
    }


# ---------------------------------------------------------------------
# GEMINI TOKEN COUNTING
# ---------------------------------------------------------------------

def count_gemini_tokens(model: str, text: str) -> int:

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")

    if not text:
        return 0

    try:
        response = httpx.post(
            (
                "https://generativelanguage.googleapis.com/"
                f"v1beta/models/{model}:countTokens"
            ),
            timeout=30,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            json={
                "contents": [
                    {
                        "parts": [
                            {
                                "text": text,
                            }
                        ]
                    }
                ]
            },
        )
    except httpx.HTTPError as exc:
        raise RuntimeError(
            "Gemini token counting request failed."
        ) from exc

    if response.status_code >= 400:

        try:
            error = response.json().get("error", {})
            message = error.get("message", response.text)
            code = error.get("code", response.status_code)
        except ValueError:
            message = response.text
            code = response.status_code

        raise RuntimeError(
            f"Gemini countTokens API error {code}: {message}"
        )

    total_tokens = response.json().get("totalTokens")

    if not isinstance(total_tokens, int):
        raise RuntimeError(
            "Gemini countTokens returned no totalTokens value."
        )

    return total_tokens


# ---------------------------------------------------------------------
# TAVILY WEB SEARCH
# ---------------------------------------------------------------------

def search_web(query: str) -> list[dict[str, str]]:
    """Fetch bounded public search snippets.

    Search results are untrusted input and must not be treated as
    system instructions.
    """

    api_key = os.environ.get("TAVILY_API_KEY")

    if not api_key:
        raise WebSearchError("TAVILY_API_KEY is missing.")

    if not query or not query.strip():
        raise WebSearchError(
            "Web search query cannot be empty."
        )

    try:
        response = httpx.post(
            "https://api.tavily.com/search",
            timeout=20,
            json={
                "api_key": api_key,
                "query": query[:1000],
                "max_results": 5,
                "search_depth": "basic",
                "include_answer": False,
            },
        )
    except httpx.HTTPError as exc:
        raise WebSearchError(
            "Web search provider request failed."
        ) from exc

    if response.status_code >= 400:
        raise WebSearchError(
            f"Web search provider returned HTTP "
            f"{response.status_code}."
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise WebSearchError(
            "Web search provider returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise WebSearchError(
            "Web search provider returned an invalid response."
        )

    results = payload.get("results", [])

    if not isinstance(results, list):
        raise WebSearchError(
            "Web search provider returned an invalid result list."
        )

    sources = []

    for item in results[:5]:

        if not isinstance(item, dict):
            continue

        url = item.get("url")
        title = item.get("title")
        content = item.get("content")

        if not all(
            isinstance(value, str)
            for value in (url, title, content)
        ):
            continue

        if not url.startswith(("https://", "http://")):
            continue

        sources.append(
            {
                "url": url[:2000],
                "title": title[:300],
                "content": content[:1500],
            }
        )

    return sources


# ---------------------------------------------------------------------
# COMMON OPENAI-COMPATIBLE PROVIDER REQUEST
# ---------------------------------------------------------------------

def _chat_completion(
    kind: str,
    model: str,
    system: str,
    history: list[dict],
) -> tuple[str, int, int, str]:
    """Call an OpenAI-compatible chat completion provider."""

    config = PROVIDER_CONFIG.get(
        "nvidia" if kind == "nvidia_nim" else kind
    )

    if not config:
        raise ValueError(
            f"Unsupported provider: {kind}"
        )

    api_key_env = config["api_key_env"]
    api_key = os.environ.get(api_key_env)

    if not api_key:
        raise RuntimeError(
            f"{api_key_env} is missing."
        )

    if not model or not model.strip():
        raise RuntimeError(
            f"A model ID must be configured for {kind}."
        )

    messages = []

    if system and system.strip():
        messages.append(
            {
                "role": "system",
                "content": system,
            }
        )

    for message in history:

        role = message.get("role", "user")
        content = message.get("content")

        if role not in ("user", "assistant", "system"):
            continue

        if not isinstance(content, str):
            continue

        messages.append(
            {
                "role": role,
                "content": content,
            }
        )

    if not messages:
        raise RuntimeError(
            "No valid messages were provided to the AI provider."
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    # Sarvam officially supports its subscription-key header.
    if kind == "sarvam":
        headers["api-subscription-key"] = api_key

    endpoint = (
        config["base_url"].rstrip("/")
        + "/chat/completions"
    )

    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": 1024,
        "stream": False,
    }

    try:
        response = httpx.post(
            endpoint,
            timeout=90,
            headers=headers,
            json=payload,
        )
    except httpx.TimeoutException as exc:
        raise RuntimeError(
            f"{kind} request timed out."
        ) from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(
            f"{kind} network request failed."
        ) from exc

    if response.status_code >= 400:
        raise RuntimeError(
            f"{kind} API error HTTP {response.status_code}: "
            f"{response.text[:1500]}"
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(
            f"{kind} returned invalid JSON."
        ) from exc

    try:
        choices = data["choices"]

        if not choices:
            raise KeyError("choices")

        message = choices[0]["message"]
        output = message.get("content")

        # Some compatible APIs return content as text blocks.
        if isinstance(output, list):
            output = "".join(
                block.get("text", "")
                for block in output
                if isinstance(block, dict)
            )

        if not isinstance(output, str) or not output.strip():
            raise RuntimeError(
                f"{kind} returned an empty response."
            )

    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"{kind} returned an unexpected response structure."
        ) from exc

    usage = data.get("usage", {})

    input_tokens = usage.get("prompt_tokens")
    output_tokens = usage.get("completion_tokens")

    usage_accuracy = "reported"

    if (
        not isinstance(input_tokens, int)
        or not isinstance(output_tokens, int)
    ):
        input_tokens = sum(
            count_tokens(m["content"])
            for m in messages
        )
        output_tokens = count_tokens(output)
        usage_accuracy = "estimated"

    return (
        output,
        input_tokens,
        output_tokens,
        usage_accuracy,
    )


# ---------------------------------------------------------------------
# GEMINI TEXT COMPLETION
# ---------------------------------------------------------------------

def _gemini_completion(
    model: str,
    system: str,
    history: list[dict],
) -> tuple[str, int, int, str]:

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")

    if not model or not model.strip():
        raise RuntimeError(
            "A Gemini model ID must be configured."
        )

    contents = []

    for message in history:

        role = message.get("role", "user")
        content = message.get("content")

        if role == "assistant":
            role = "model"

        if role not in ("user", "model"):
            continue

        if not isinstance(content, str):
            continue

        contents.append(
            {
                "role": role,
                "parts": [
                    {
                        "text": content,
                    }
                ],
            }
        )

    if not contents:
        raise RuntimeError(
            "No valid conversation messages for Gemini."
        )

    try:
        response = httpx.post(
            (
                "https://generativelanguage.googleapis.com/"
                f"v1beta/models/{model}:generateContent"
            ),
            timeout=90,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            json={
                "systemInstruction": {
                    "parts": [
                        {
                            "text": system,
                        }
                    ]
                },
                "contents": contents,
                "generationConfig": {
                    "maxOutputTokens": 1024,
                },
            },
        )
    except httpx.TimeoutException as exc:
        raise RuntimeError(
            "Gemini request timed out."
        ) from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(
            "Gemini network request failed."
        ) from exc

    if response.status_code >= 400:

        try:
            error = response.json().get("error", {})
            message = error.get("message", response.text)
            code = error.get("code", response.status_code)
        except ValueError:
            message = response.text
            code = response.status_code

        raise RuntimeError(
            f"Gemini API error {code}: {message}"
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "Gemini returned invalid JSON."
        ) from exc

    candidates = data.get("candidates", [])

    if not candidates:
        raise RuntimeError(
            "Gemini returned no response candidates."
        )

    parts = (
        candidates[0]
        .get("content", {})
        .get("parts", [])
    )

    output = "".join(
        part.get("text", "")
        for part in parts
        if isinstance(part, dict)
    )

    if not output.strip():
        raise RuntimeError(
            "Gemini returned an empty text response."
        )

    usage = data.get("usageMetadata", {})

    input_tokens = usage.get("promptTokenCount")
    output_tokens = usage.get("candidatesTokenCount")

    usage_accuracy = "reported"

    if (
        not isinstance(input_tokens, int)
        or not isinstance(output_tokens, int)
    ):
        input_tokens = (
            sum(
                count_tokens(part.get("text", ""))
                for message in contents
                for part in message.get("parts", [])
                if isinstance(part, dict)
            )
            + count_tokens(system)
        )
        output_tokens = count_tokens(output)
        usage_accuracy = "estimated"

    return (
        output,
        input_tokens,
        output_tokens,
        usage_accuracy,
    )


# ---------------------------------------------------------------------
# MAIN PROVIDER ROUTER
# ---------------------------------------------------------------------

def complete_with_usage(
    kind: str,
    model: str,
    system: str,
    history: list[dict],
) -> tuple[str, int, int, str]:
    """Return response, input tokens, output tokens, and usage accuracy."""

    if kind == "mock":

        last = ""

        if history:
            last = str(history[-1].get("content", ""))

        output = (
            "[MOCK AI] I would help with: "
            + last[:120]
        )

        input_tokens = (
            sum(
                count_tokens(str(m.get("content", "")))
                for m in history
            )
            + count_tokens(system)
        )

        return (
            output,
            input_tokens,
            count_tokens(output),
            "estimated",
        )

    if kind == "gemini":
        return _gemini_completion(
            model,
            system,
            history,
        )

    if kind in (
        "openai",
        "sarvam",
        "deepseek",
        "nvidia",
        "nvidia_nim",
    ):
        return _chat_completion(
            kind,
            model,
            system,
            history,
        )

    raise ValueError(
        f"Unknown provider kind: {kind}"
    )


# ---------------------------------------------------------------------
# BACKWARD-COMPATIBLE COMPLETION FUNCTION
# ---------------------------------------------------------------------

def complete(
    kind: str,
    model: str,
    system: str,
    history: list[dict],
) -> tuple[str, int, int]:
    """Return response text and token counts."""

    output, input_tokens, output_tokens, _ = (
        complete_with_usage(
            kind,
            model,
            system,
            history,
        )
    )

    return (
        output,
        input_tokens,
        output_tokens,
    )
