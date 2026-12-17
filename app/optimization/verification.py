from datetime import timedelta
import hashlib
import hmac
import secrets

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import AIProvider, OptimizationHistory, OptimizationVerification, User, now

VERIFICATION_MINUTES = 10


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _provider_fingerprint(provider: AIProvider | None) -> str | None:
    return f"{provider.kind}:{provider.model}" if provider else None


def issue_verification(
    db: Session,
    user: User,
    history: OptimizationHistory,
    prompt: str,
    provider: AIProvider | None,
) -> str:
    token = secrets.token_urlsafe(32)
    db.add(OptimizationVerification(
        history_id=history.id,
        user_id=user.id,
        department_id=user.department_id,
        provider_id=provider.id if provider else None,
        prompt_hash=_hash(prompt),
        token_hash=_hash(token),
        model_name=_provider_fingerprint(provider),
        expires_at=now() + timedelta(minutes=VERIFICATION_MINUTES),
    ))
    return token


def consume_verification_record(
    db: Session,
    token: str,
    user: User,
    prompt: str,
    provider: AIProvider | None,
) -> OptimizationHistory | None:
    if not token:
        return None
    verification = db.scalar(
        select(OptimizationVerification).where(
            OptimizationVerification.token_hash == _hash(token)
        )
    )
    if not verification:
        return None
    history = db.get(OptimizationHistory, verification.history_id)
    expected_prompt_hash = _hash(prompt)
    if (
        not history
        or history.user_id != user.id
        or history.optimized_prompt != prompt
        or history.optimization_status not in {"optimized", "already_optimized", "corrected"}
        or verification.user_id != user.id
        or verification.department_id != user.department_id
        or verification.provider_id != (provider.id if provider else None)
        or verification.model_name != _provider_fingerprint(provider)
        or not hmac.compare_digest(verification.prompt_hash, expected_prompt_hash)
        or verification.consumed_at is not None
        or verification.expires_at <= now()
    ):
        return None

    result = db.execute(
        update(OptimizationVerification)
        .where(
            OptimizationVerification.id == verification.id,
            OptimizationVerification.consumed_at.is_(None),
            OptimizationVerification.expires_at > now(),
        )
        .values(consumed_at=now())
    )
    return history if result.rowcount == 1 else None


def consume_verification(
    db: Session,
    token: str,
    user: User,
    prompt: str,
    provider: AIProvider | None,
) -> bool:
    return consume_verification_record(db, token, user, prompt, provider) is not None
