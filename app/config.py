"""Application settings loaded from the parent .env file."""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the project root.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE, override=False)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://governance:governance@localhost:5432/governance"
)

APP_SECRET = os.getenv("APP_SECRET", "").strip()
if len(APP_SECRET) < 32:
    raise RuntimeError(
        "APP_SECRET must be set to a persistent value of at least 32 characters."
    )
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "60"))
CLASSIFIER = os.getenv("CLASSIFIER", "semantic")
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
APP_ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("APP_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if APP_ENV == "production" and not DATABASE_URL.startswith(
    ("postgresql://", "postgresql+psycopg://")
):
    raise RuntimeError("Production deployments must use PostgreSQL.")
if APP_ENV == "production" and not os.getenv("DATABASE_URL"):
    raise RuntimeError("DATABASE_URL must be explicitly configured in production.")
if APP_ENV == "production" and (
    not APP_ALLOWED_HOSTS or "*" in APP_ALLOWED_HOSTS
):
    raise RuntimeError(
        "APP_ALLOWED_HOSTS must list the production hostnames when APP_ENV=production."
    )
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
