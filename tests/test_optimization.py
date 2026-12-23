import hashlib
import sys
import types
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import seed
from app.db import SessionLocal
from app.main import app
from app.models import AIProvider, OptimizationHistory, OptimizationVerification, User, now
from app.optimization.service import optimize_prompt, validate_draft
from app.optimization.tokenizer import count_tokens
from app.optimization.validation import validate_optimization
from app.optimization.verification import consume_verification
from app import providers


def test_nvidia_nim_provider_kind_uses_compatible_endpoint(monkeypatch):
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "test-nvidia-key")
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "NIM response"}}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 3},
            },
        )

    monkeypatch.setattr(providers.httpx, "post", fake_post)
    result = providers.complete_with_usage(
        "nvidia_nim",
        "nvidia/test-model",
        "You are helpful.",
        [{"role": "user", "content": "Say hello."}],
    )

    assert result == ("NIM response", 8, 3, "reported")
    assert requests[0][0] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert requests[0][1]["headers"]["Authorization"] == "Bearer test-nvidia-key"
    assert requests[0][1]["json"]["model"] == "nvidia/test-model"


@pytest.fixture(scope="module")
def optimization_env(tmp_path_factory):
    creds = seed.run(reset=True, creds_path=str(tmp_path_factory.mktemp("opt-creds") / "users.csv"))
    client = TestClient(app)

    def login(email):
        response = client.post(
            "/auth/login",
            data={"username": email, "password": creds[email]},
        )
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    return client, login


def test_empty_prompt_assessment_returns_zero_counts(optimization_env):
    client, login = optimization_env
    response = client.post("/optimization/assess", json={"prompt": "  "}, headers=login("hr.emp01@company.test"))
    assert response.status_code == 200
    assert response.json()["status"] == "empty"
    assert response.json()["original_token_count"] == 0
    assert response.json()["verification_token"] is None


def test_assess_and_optimize_issue_exact_prompt_verification(optimization_env):
    client, login = optimization_env
    headers = login("hr.emp01@company.test")
    original = (
        "Can you please explain to me in a very detailed manner what machine learning is "
        "and how it works, and please make sure that you include some examples so that "
        "beginners can understand it easily."
    )
    assessment = client.post("/optimization/assess", json={"prompt": original}, headers=headers).json()
    assert assessment["status"] == "optimization_required"
    assert assessment["verification_token"] is None

    response = client.post(
        "/optimization/optimize",
        json={"prompt": original, "method": "rule_based"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "optimized"
    assert result["optimized_prompt"] == "Explain in detail what machine learning is and how it works, and include beginner-friendly examples."
    assert result["original_token_count"] > result["optimized_token_count"]
    assert result["tokens_saved"] == result["original_token_count"] - result["optimized_token_count"]
    assert result["savings_percentage"] > 0
    assert result["verification_token"]

    db = SessionLocal()
    record = db.get(OptimizationHistory, result["optimization_id"])
    assert record.original_prompt == original
    assert record.optimized_prompt == result["optimized_prompt"]
    db.close()


def test_verbose_pandas_prompt_is_compressed_and_preserves_requirements(optimization_env):
    client, login = optimization_env
    headers = login("hr.emp01@company.test")
    prompt = (
        "Hello AI, I hope you are doing really well today! Could you please help me out with something? "
        "I have a dataset in Python using the pandas library, and there are a lot of missing values and "
        "duplicate rows in it. I really need you to write a Python function that will take my dataframe, "
        "remove all the duplicate rows, fill in any missing numerical values with the average of that "
        "column, and then give me back the clean dataframe. Please make sure the code is easy to read "
        "and works properly. Thank you so much in advance!"
    )
    assessment = client.post("/optimization/assess", json={"prompt": prompt}, headers=headers).json()
    assert assessment["status"] == "optimization_required"

    response = client.post(
        "/optimization/optimize",
        json={"prompt": prompt, "method": "rule_based"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()

    assert result["status"] == "optimized"
    assert result["optimized_prompt"] == (
        "I have a pandas DataFrame with missing values and duplicate rows. "
        "Write a Python function that accepts a pandas DataFrame, removes duplicate rows, "
        "fills missing numerical values with each column's mean, and returns the cleaned DataFrame. "
        "Keep the function readable and correct."
    )
    assert result["tokens_saved"] > 0
    assert result["verification_token"]


def test_already_optimized_prompt_gets_verified_without_fake_savings(optimization_env):
    client, login = optimization_env
    result = client.post(
        "/optimization/assess",
        json={"prompt": "Explain photosynthesis."},
        headers=login("hr.emp01@company.test"),
    ).json()
    assert result["status"] == "already_optimized"
    assert result["tokens_saved"] == 0
    assert result["savings_percentage"] == 0
    assert result["verification_token"]


def test_rule_engine_removes_safe_repetition():
    result = optimize_prompt("The the report is ready. The report is ready.")
    assert result.prompt == "The report is ready."
    assert result.method == "rule_based"
    assert validate_draft("The the report is ready. The report is ready.", result.prompt)[0]


def test_optimizer_does_not_remove_recipient_or_edit_equations():
    equation = "x = 2 + 2"
    prompt = f"Send the final draft to me. Preserve {equation}."
    result = optimize_prompt(prompt)
    assert "to me" in result.prompt
    assert equation in result.prompt


def test_context_aware_engine_preserves_code_and_math():
    code = "```python\nx = 2026\nprint(x)\n```"
    prompt = f"Please explain this example and retain it:\n{code}\nDo not change 3.14 or 2026-12-17. Use $x^2 + 1$."
    result = optimize_prompt(prompt)
    assert result.method == "context_aware"
    assert code in result.prompt
    assert "$x^2 + 1$" in result.prompt
    assert validate_draft(prompt, result.prompt)[0]


def test_long_context_uses_conservative_extractive_method():
    sentence = "The quarterly report summarizes customer satisfaction trends."
    prompt = (sentence + " ") * 80 + "Retain the report's main finding."
    result = optimize_prompt(prompt)
    assert result.method == "extractive"
    assert "customer satisfaction trends" in result.prompt
    assert "main finding" in result.prompt
    assert len(result.prompt) < len(prompt)


def test_validation_rejects_changed_numbers_and_negation():
    valid, reason = validate_optimization(
        "Do not change API-17 by 2026-12-17.",
        "Change API-18 by 2026-12-18.",
    )
    assert not valid
    assert "numeric values or dates" in reason


def test_validation_accepts_equivalent_exclude_restriction():
    valid, reason = validate_optimization(
        "Do not include code.",
        "Exclude code.",
    )

    assert valid
    assert reason == "Protected content and restriction checks passed."


def test_validation_rejects_removed_conditions():
    valid, reason = validate_optimization(
        "Only include results if verified.",
        "Include results.",
    )

    assert not valid
    assert "restrictions or conditions" in reason


def test_semantic_acronym_rejection_keeps_original_verified_and_sendable(
    optimization_env, monkeypatch
):
    client, login = optimization_env
    headers = login("manager@company.test")
    db = SessionLocal()
    provider = db.scalar(select(AIProvider).where(AIProvider.name == "mock"))
    provider.enabled = True
    db.commit()
    db.close()

    rewrite_systems = []

    def fake_completion(kind, model, system, history):
        if "strict semantic-equivalence verifier" in system:
            response = '{"equivalent": true, "reason": "Same intent."}'
        else:
            rewrite_systems.append(system)
            response = "Summarize the logs."
        return response, 10, 4, "reported"

    monkeypatch.setattr(providers, "complete_with_usage", fake_completion)
    prompt = "Prepare a PDF summary of the API and SQL logs."

    try:
        optimized = client.post(
            "/optimization/optimize",
            json={"prompt": prompt, "method": "semantic", "provider": "mock"},
            headers=headers,
        )
        assert optimized.status_code == 200, optimized.text
        result = optimized.json()
        assert result["status"] == "already_optimized"
        assert result["optimized_prompt"] == prompt
        assert result["verification_token"]
        assert "technical acronyms" in result["message"]
        assert "verified for sending" in result["message"]
        assert "Preserve every technical acronym exactly as written" in rewrite_systems[0]

        sent = client.post(
            "/ai/chat",
            json={
                "prompt": prompt,
                "provider": "mock",
                "optimization_token": result["verification_token"],
            },
            headers=headers,
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["decision"] == "ALLOW"
    finally:
        db = SessionLocal()
        provider = db.scalar(select(AIProvider).where(AIProvider.name == "mock"))
        provider.enabled = False
        db.commit()
        db.close()


def test_semantic_method_requires_configured_provider():
    with pytest.raises(ValueError, match="approved provider"):
        optimize_prompt("Explain this request.", method="semantic")


def test_semantic_method_requires_a_positive_meaning_check():
    original = "Write a Python function to remove duplicates."
    candidate = "Create a Python function that removes duplicate rows."

    with pytest.raises(ValueError, match="meaning verifier"):
        optimize_prompt(
            original,
            method="semantic",
            semantic_rewriter=lambda prompt: candidate,
        )

    with pytest.raises(ValueError, match="could not confirm"):
        optimize_prompt(
            original,
            method="semantic",
            semantic_rewriter=lambda prompt: candidate,
            semantic_verifier=lambda source, result: (False, "A requirement changed."),
        )

    result = optimize_prompt(
        original,
        method="semantic",
        semantic_rewriter=lambda prompt: candidate,
        semantic_verifier=lambda source, output: (True, "Equivalent."),
    )
    assert result.prompt == candidate
    assert result.method == "semantic"


def test_llmlingua_request_falls_back_explicitly():
    draft = optimize_prompt("Can you please explain this?", method="llmlingua")
    assert draft.method == "rule_based"
    assert draft.fallback_reason


def test_tokenizer_reports_exact_model_encoding_or_estimate(monkeypatch):
    class FakeEncoding:
        name = "fake_encoding"

        def encode(self, text):
            return text.split()

    fake_tiktoken = types.SimpleNamespace(
        encoding_for_model=lambda model: FakeEncoding(),
        get_encoding=lambda name: FakeEncoding(),
    )
    monkeypatch.setitem(sys.modules, "tiktoken", fake_tiktoken)

    exact = count_tokens("one two", "openai", "fake-model")
    estimated = count_tokens("one two", "anthropic", "claude-model")
    assert exact.count == 2 and exact.accuracy == "exact"
    assert estimated.accuracy == "estimated"


def test_supported_openai_model_uses_its_local_tokenizer():
    tiktoken = pytest.importorskip("tiktoken")
    prompt = "Write a concise Python function."
    expected = len(tiktoken.encoding_for_model("gpt-4o-mini").encode(prompt))

    result = count_tokens(prompt, "openai", "gpt-4o-mini")

    assert result.count == expected
    assert result.accuracy == "exact"
    assert result.tokenizer == "o200k_base"


@pytest.mark.parametrize(
    ("kind", "model", "key_name", "response_body"),
    [
        (
            "openai",
            "gpt-4o-mini",
            "OPENAI_API_KEY",
            {
                "choices": [{"message": {"content": "done"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 2},
            },
        ),
        (
            "gemini",
            "gemini-3.5-flash-lite",
            "GEMINI_API_KEY",
            {
                "candidates": [{"content": {"parts": [{"text": "done"}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 2},
            },
        ),
    ],
)
def test_provider_usage_is_reported_as_actual_model_usage(
    monkeypatch, kind, model, key_name, response_body
):
    class Response:
        status_code = 200

        def json(self):
            return response_body

    monkeypatch.setenv(key_name, "test-key-not-used")
    monkeypatch.setattr(providers.httpx, "post", lambda *args, **kwargs: Response())

    result = providers.complete_with_usage(
        kind, model, "system instructions", [{"role": "user", "content": "request"}]
    )

    assert result == ("done", 12, 2, "reported")


def test_gemini_missing_usage_metadata_is_marked_estimated(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "done"}]}}]}

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    monkeypatch.setattr(providers.httpx, "post", lambda *args, **kwargs: Response())

    result = providers.complete_with_usage(
        "gemini", "gemini-3.5-flash-lite", "system instructions",
        [{"role": "user", "content": "request"}],
    )

    assert result[0] == "done"
    assert result[1] > 0
    assert result[2] > 0
    assert result[3] == "estimated"


def test_gemini_token_count_uses_provider_tokenizer(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"totalTokens": 27}

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    monkeypatch.setattr(providers.httpx, "post", fake_post)

    assert providers.count_gemini_tokens("gemini-3.5-flash-lite", "Short test.") == 27
    assert calls[0][0].endswith("/models/gemini-3.5-flash-lite:countTokens")
    assert calls[0][1]["json"] == {
        "contents": [{"parts": [{"text": "Short test."}]}]
    }


def test_verification_is_bound_to_user_prompt_provider_expiry_and_single_use(optimization_env):
    client, login = optimization_env
    response = client.post(
        "/optimization/optimize",
        json={"prompt": "Can you please explain the employee handbook policy?", "method": "rule_based"},
        headers=login("hr.emp01@company.test"),
    ).json()
    assert response["verification_token"]

    db = SessionLocal()
    history = db.get(OptimizationHistory, response["optimization_id"])
    user = db.get(User, history.user_id)
    provider = db.get(AIProvider, history.provider_id) if history.provider_id else None
    token = response["verification_token"]
    assert not consume_verification(db, token, user, "edited prompt", provider)

    other_user = db.scalar(select(User).where(User.email == "manager@company.test"))
    assert not consume_verification(db, token, other_user, response["optimized_prompt"], provider)
    assert consume_verification(db, token, user, response["optimized_prompt"], provider)
    db.commit()
    assert not consume_verification(db, token, user, response["optimized_prompt"], provider)

    expired_response = client.post(
        "/optimization/assess",
        json={"prompt": "Explain photosynthesis."},
        headers=login("hr.emp01@company.test"),
    ).json()
    expired_verification = db.scalar(
        select(OptimizationVerification).where(
            OptimizationVerification.token_hash
            == hashlib.sha256(expired_response["verification_token"].encode()).hexdigest()
        )
    )
    assert expired_verification is not None
    expired_verification.expires_at = now() - timedelta(seconds=1)
    db.commit()
    assert not consume_verification(
        db, expired_response["verification_token"], user, "Explain photosynthesis.", provider
    )
    db.close()


def test_optimization_endpoints_require_authentication(optimization_env):
    client, _ = optimization_env
    assert client.post("/optimization/assess", json={"prompt": "Explain this."}).status_code == 401
    assert client.post("/optimization/optimize", json={"prompt": "Explain this."}).status_code == 401
