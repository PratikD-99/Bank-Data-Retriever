"""Shared paths. Everything is resolved relative to the backend/ folder."""
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BACKEND_DIR / "data" / "bank_clean.db"
ENV_PATH = BACKEND_DIR / ".env"
