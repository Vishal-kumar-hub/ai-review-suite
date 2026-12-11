import os
from dotenv import load_dotenv

# Load variables from the .env file into the environment
load_dotenv()

# Absolute path of the project folder, so paths work from anywhere
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # ---- Security ----
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key")
        # Stops other websites from sending requests with your login cookie (CSRF protection)
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SAMESITE = "Lax"

    # ---- Database (SQLite file stored in /instance) ----
    _db_url = os.environ.get("DATABASE_URL", "")
    if _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql://", 1)
    SQLALCHEMY_DATABASE_URI = _db_url or "sqlite:///" + os.path.join(BASE_DIR, "instance", "app.db")

    # Only send the login cookie over HTTPS when hosted
    SESSION_COOKIE_SECURE = bool(os.environ.get("RENDER"))
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # To use MySQL instead, replace the line above with:
    # SQLALCHEMY_DATABASE_URI = "mysql+pymysql://user:password@localhost/ai_review_db"
    # and run: pip install pymysql

    # ---- File uploads ----
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    ALLOWED_RESUME_EXTENSIONS = {"pdf", "docx"}
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload limit

    # ---- Code review limits ----
    SUPPORTED_LANGUAGES = ["python", "java", "c", "javascript"]
    MAX_CODE_LENGTH = 20000  # characters

    # ---- AI settings ----
    ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
    LLM_MODEL = "claude-sonnet-4-6"
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"
       