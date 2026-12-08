
# ==========================================
# KONFIGURASI APLIKASI LOCATE MIPA
# ==========================================

import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class Config:

    # ========================================
    # KONFIGURASI LINGKUNGAN APLIKASI
    # ========================================

    APP_ENV = os.getenv(
        "APP_ENV", "development"
    ).lower()

    IS_PRODUCTION = APP_ENV == "production"

    SECRET_KEY = os.getenv("SECRET_KEY")

    if not SECRET_KEY:
        if IS_PRODUCTION:
            raise RuntimeError(
                "SECRET_KEY wajib diatur pada production."
            )

        SECRET_KEY = "dev-only-change-this"

    DEBUG = False

    APP_BASE_URL = os.getenv(
        "APP_BASE_URL",
        "http://127.0.0.1:5002"
    ).rstrip("/")

    PORT = int(os.getenv("PORT", "5002"))

    # ========================================
    # KONFIGURASI DATABASE MYSQL
    # ========================================

    MYSQL_HOST = os.getenv(
        "DB_HOST", "127.0.0.1"
    )

    MYSQL_PORT = int(
        os.getenv("DB_PORT", "3306")
    )

    MYSQL_USER = os.getenv(
        "DB_USER", "root"
    )

    MYSQL_PASSWORD = os.getenv(
        "DB_PASSWORD", ""
    )

    MYSQL_DB = os.getenv(
        "DB_NAME", "locate_mipa"
    )

    MYSQL_CURSORCLASS = "DictCursor"

    MYSQL_CHARSET = "utf8mb4"

    # ========================================
    # KONFIGURASI PENGIRIMAN EMAIL
    # ========================================

    MAIL_PROVIDER = os.getenv(
        "MAIL_PROVIDER",
        "resend" if IS_PRODUCTION else "smtp"
    ).strip().lower()

    GMAIL_CLIENT_ID = os.getenv(
        "GMAIL_CLIENT_ID", ""
    )

    GMAIL_CLIENT_SECRET = os.getenv(
        "GMAIL_CLIENT_SECRET", ""
    )

    GMAIL_REFRESH_TOKEN = os.getenv(
        "GMAIL_REFRESH_TOKEN", ""
    )

    GMAIL_SENDER_EMAIL = os.getenv(
        "GMAIL_SENDER_EMAIL", ""
    )

    RESEND_API_KEY = os.getenv(
        "RESEND_API_KEY", ""
    )

    RESEND_FROM_EMAIL = os.getenv(
        "RESEND_FROM_EMAIL", ""
    )

    MAIL_SERVER = os.getenv(
        "MAIL_SERVER", "smtp.gmail.com"
    )

    MAIL_PORT = int(
        os.getenv("MAIL_PORT", "587")
    )

    MAIL_USE_TLS = os.getenv(
        "MAIL_USE_TLS", "True"
    ).lower() == "true"

    MAIL_USERNAME = os.getenv("MAIL_USERNAME")

    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")

    MAIL_SENDER_NAME = os.getenv(
        "MAIL_SENDER_NAME", "LOCATE MIPA"
    )

    # ========================================
    # KONFIGURASI PENYIMPANAN FILE
    # ========================================

    UPLOAD_FOLDER = os.path.abspath(
        os.path.join(
            BASE_DIR,
            os.getenv(
                "UPLOAD_FOLDER",
                "static/uploads"
            )
        )
    )

    CLAIM_EVIDENCE_FOLDER = os.path.abspath(
        os.path.join(
            BASE_DIR,
            os.getenv(
                "CLAIM_EVIDENCE_FOLDER",
                "instance/claim_evidence"
            )
        )
    )

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    # ========================================
    # KONFIGURASI KEAMANAN SESSION
    # ========================================

    SESSION_COOKIE_HTTPONLY = True

    SESSION_COOKIE_SECURE = IS_PRODUCTION

    SESSION_COOKIE_SAMESITE = "Lax"
