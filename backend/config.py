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

    APP_NAME = "OX SMARTVOTE"
    PROJECT_CODE = "OX7"

    # Security keys (override in .env for production)
    SECRET_KEY = os.getenv("SECRET_KEY", "ox7-dev-secret-change-in-prod")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "ox7-jwt-secret-change-in-prod")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=8)

    # SQLite initially; supports PostgreSQL via DATABASE_URL env var
    DEFAULT_DB_PATH = os.path.join(INSTANCE_DIR, "ox_smartvote.db")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{DEFAULT_DB_PATH}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # CORS origins (supports VS Code Live Server & local testing)
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*")

    # Verification & Email OTP settings (100% free Gmail SMTP optional)
    OTP_EXPIRY_SECONDS = int(os.getenv("OTP_EXPIRY_SECONDS", "300"))
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")

    # Ballot encryption key (persisted locally for academic prototype stability)
    ENCRYPTION_KEY_FILE = os.path.join(INSTANCE_DIR, "ballot.key")


class TestConfig(Config):
    """Isolated configuration used by Pytest (disables live SMTP network calls)."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    MAIL_USERNAME = ""
    MAIL_PASSWORD = ""