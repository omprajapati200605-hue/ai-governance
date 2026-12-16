"""Application settings loaded from the parent .env file."""
import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

# Load .env from C:\Users\hp\Downloads\ai-governance\.env
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE, override=False)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://governance:governance@localhost:5432/governance"
)

APP_SECRET = os.getenv("APP_SECRET") or secrets.token_urlsafe(32)
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "60"))
CLASSIFIER = os.getenv("CLASSIFIER", "semantic")
MAX_FAILED_LOGINS = 5

DEFAULT_GLOBAL_POLICY = {
    "min_on_topic_score": 2.0,
    "unrelated_below": 1.0,
    "daily_prompt_limit": 200,
    "pii_action": "alert",
    "high_risk_action": "block",
    "allow_web": True,
    "blocked_terms": [],
}
