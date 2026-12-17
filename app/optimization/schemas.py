from typing import Literal
from pydantic import BaseModel, Field


OptimizationMethod = Literal[
    "auto", "rule_based", "extractive", "context_aware", "semantic", "llmlingua"
]


class OptimizationRequest(BaseModel):
    prompt: str = Field(max_length=8000)
    method: OptimizationMethod = "semantic"
    provider: str | None = Field(default=None, max_length=40)


class OptimizationAssessmentRequest(BaseModel):
    prompt: str = Field(max_length=8000)
    provider: str | None = Field(default=None, max_length=40)
