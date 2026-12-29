import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

# Load optional .env file from project root or backend folder
load_dotenv(os.path.join(BASE_DIR, ".env"))
load_dotenv(os.path.join(os.path.dirname(BASE_DIR), ".env"))


class Config:
    """Base configuration for OX SMARTVOTE (OX7) Flask backend."""

    APP_NAME = "OnceVote"
    PROJECT_CODE = "ONCEVOTE"

    # Security keys (override in .env for production)
    SECRET_KEY = os.getenv("SECRET_KEY", "ox7-dev-secret-change-in-prod")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "ox7-jwt-secret-change-in-prod")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=8)

    # SQLite locally; supports PostgreSQL via DATABASE_URL env var
    DEFAULT_DB_PATH = os.path.join(INSTANCE_DIR, "ox_smartvote.db")
    _raw_db_url = os.getenv("DATABASE_URL", "").strip()
    if _raw_db_url.startswith("postgres://"):
        _raw_db_url = "postgresql+psycopg://" + _raw_db_url[len("postgres://"):]
    elif _raw_db_url.startswith("postgresql://"):
        _raw_db_url = "postgresql+psycopg://" + _raw_db_url[len("postgresql://"):]
    SQLALCHEMY_DATABASE_URI = _raw_db_url or f"sqlite:///{DEFAULT_DB_PATH}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"pool_pre_ping": True, "pool_recycle": 240}
        if _raw_db_url
        else {}
    )

    # CORS origins
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*")

    # Verification & Email OTP settings (Gmail SMTP locally + optional HTTPS Email API for Render free tier)
    OTP_EXPIRY_SECONDS = int(os.getenv("OTP_EXPIRY_SECONDS", "300"))
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
    BREVO_SENDER_EMAIL = os.getenv("BREVO_SENDER_EMAIL", "")
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
    RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "")

    # Ballot encryption key (env var recommended for cloud; persists locally in ballot.key)
    BALLOT_ENCRYPTION_KEY = os.getenv("BALLOT_ENCRYPTION_KEY", "")
    ENCRYPTION_KEY_FILE = os.path.join(INSTANCE_DIR, "ballot.key")


class TestConfig(Config):
    """Isolated configuration used by Pytest (disables live email network calls)."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    MAIL_USERNAME = ""
    MAIL_PASSWORD = ""
    BREVO_API_KEY = ""
    RESEND_API_KEY = ""
    BALLOT_ENCRYPTION_KEY = ""