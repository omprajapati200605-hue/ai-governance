"""PostgreSQL tables. The spec listed companies, departments, users, roles, user_role; the rest are needed for monitoring."""
from datetime import datetime, timezone
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def pk(): return mapped_column(Integer, primary_key=True)

class Company(Base):
    __tablename__ = "companies"; id: Mapped[int] = pk(); name: Mapped[str] = mapped_column(String(200))
class Department(Base):
    __tablename__ = "departments"; id: Mapped[int] = pk()
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id")); name: Mapped[str] = mapped_column(String(80), unique=True)
class Role(Base):
    __tablename__ = "roles"; id: Mapped[int] = pk(); name: Mapped[str] = mapped_column(String(40), unique=True)
class UserRole(Base):
    __tablename__ = "user_role"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), primary_key=True)
class User(Base):
    __tablename__ = "users"; id: Mapped[int] = pk()
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)   # None = company manager
    employee_code: Mapped[str] = mapped_column(String(20), unique=True)
    full_name: Mapped[str] = mapped_column(String(120)); email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300)); is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0); created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    roles: Mapped[list[Role]] = relationship(secondary="user_role", lazy="selectin")
class Client(Base):
    __tablename__ = "clients"; id: Mapped[int] = pk()
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id")); name: Mapped[str] = mapped_column(String(200))
class ClientProfile(Base):
    __tablename__ = "client_profiles"
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True)
    industry: Mapped[str] = mapped_column(String(100))
    contact_name: Mapped[str] = mapped_column(String(120))
    contact_email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(30))
    location: Mapped[str] = mapped_column(String(120))
    account_tier: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text)
class AIProvider(Base):
    __tablename__ = "ai_providers"; id: Mapped[int] = pk(); name: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(20)); model: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    allowed_departments: Mapped[list] = mapped_column(JSON, default=list)       # [] = every department
class GlobalPolicy(Base):
    __tablename__ = "global_policy"; id: Mapped[int] = pk(); data: Mapped[dict] = mapped_column(JSON)
class DepartmentPolicy(Base):
    __tablename__ = "department_policies"; department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
class Conversation(Base):
    __tablename__ = "conversations"; id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True, nullable=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), index=True, nullable=True)
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("ai_providers.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class Message(Base):
    __tablename__ = "messages"; id: Mapped[int] = pk()
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(10))                                # user | assistant
    content: Mapped[str] = mapped_column(Text); input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0); created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class OptimizationHistory(Base):
    __tablename__ = "optimization_history"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("ai_providers.id"), nullable=True)
    original_prompt: Mapped[str] = mapped_column(Text)
    optimized_prompt: Mapped[str] = mapped_column(Text)
    original_token_count: Mapped[int] = mapped_column(Integer, default=0)
    optimized_token_count: Mapped[int] = mapped_column(Integer, default=0)
    tokens_saved: Mapped[int] = mapped_column(Integer, default=0)
    savings_percentage: Mapped[float] = mapped_column(Float, default=0)
    count_accuracy: Mapped[str] = mapped_column(String(20), default="estimated")
    optimization_method: Mapped[str] = mapped_column(String(30))
    optimization_status: Mapped[str] = mapped_column(String(20))
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    validation_status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
class OptimizationModelUsage(Base):
    __tablename__ = "optimization_model_usage"
    id: Mapped[int] = pk()
    history_id: Mapped[int] = mapped_column(ForeignKey("optimization_history.id"), index=True)
    provider_name: Mapped[str] = mapped_column(String(40))
    model_name: Mapped[str] = mapped_column(String(120))
    operation: Mapped[str] = mapped_column(String(20))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    accuracy: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class OptimizationVerification(Base):
    __tablename__ = "optimization_verifications"
    id: Mapped[int] = pk()
    history_id: Mapped[int] = mapped_column(ForeignKey("optimization_history.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("ai_providers.id"), nullable=True)
    prompt_hash: Mapped[str] = mapped_column(String(64), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class PolicyDecision(Base):
    __tablename__ = "policy_decisions"; id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True, nullable=True)
    client_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decision: Mapped[str] = mapped_column(String(10), index=True)                # ALLOW | BLOCK | REVIEW
    topic: Mapped[str | None] = mapped_column(String(40), nullable=True); score: Mapped[float] = mapped_column(Float, default=0)
    reasons: Mapped[list] = mapped_column(JSON, default=list); checks: Mapped[list] = mapped_column(JSON, default=list)
    prompt: Mapped[str] = mapped_column(Text); created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
class SecurityAlert(Base):
    __tablename__ = "security_alerts"; id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id")); department_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    decision_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[str] = mapped_column(String(10)); kind: Mapped[str] = mapped_column(String(60)); detail: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False); created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class ReviewItem(Base):
    __tablename__ = "review_queue"; id: Mapped[int] = pk(); decision_id: Mapped[int] = mapped_column(Integer)
    conversation_id: Mapped[str] = mapped_column(String(36)); user_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    prompt: Mapped[str] = mapped_column(Text); status: Mapped[str] = mapped_column(String(10), default="pending")
    reviewer_id: Mapped[int | None] = mapped_column(Integer, nullable=True); note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now); reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
class AuditLog(Base):
    __tablename__ = "audit_log"; id: Mapped[int] = pk(); actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60)); target: Mapped[str] = mapped_column(String(120), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict); created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = pk()
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    uploaded_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(1000))
    file_type: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = pk()
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now
    )
