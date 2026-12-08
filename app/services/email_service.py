# ============================================
# LOCATE MIPA - LAYANAN PENGIRIMAN EMAIL
# ============================================

import smtplib
import ssl
import json
import base64

from email.message import EmailMessage
from email.utils import formataddr
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from config import Config


# ============================================
# 1. PENGIRIMAN EMAIL MELALUI SMTP
# ============================================

def send_smtp_email(recipient, subject, body):

    if not Config.MAIL_USERNAME or not Config.MAIL_PASSWORD:
        raise RuntimeError(
            "Konfigurasi SMTP belum lengkap."
        )

    message = EmailMessage()

    message["From"] = formataddr(
        (Config.MAIL_SENDER_NAME, Config.MAIL_USERNAME)
    )

    message["To"] = recipient
    message["Subject"] = subject

    message.set_content(body)

    with smtplib.SMTP(
        Config.MAIL_SERVER,
        Config.MAIL_PORT,
        timeout=15
    ) as server:

        server.starttls(
            context=ssl.create_default_context()
        )

        server.login(
            Config.MAIL_USERNAME,
            Config.MAIL_PASSWORD
        )

        server.send_message(message)

    return True


# ============================================
# 2. PENGIRIMAN EMAIL MELALUI RESEND API
# ============================================

def send_resend_email(recipient, subject, body):

    if not Config.RESEND_API_KEY:
        raise RuntimeError(
            "RESEND_API_KEY belum dikonfigurasi."
        )

    if not Config.RESEND_FROM_EMAIL:
        raise RuntimeError(
            "RESEND_FROM_EMAIL belum dikonfigurasi."
        )

    payload = {
        "from": formataddr(
            (
                Config.MAIL_SENDER_NAME,
                Config.RESEND_FROM_EMAIL
            )
        ),
        "to": [recipient],
        "subject": subject,
        "text": body
    }

    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": (
                "Bearer " + Config.RESEND_API_KEY
            ),
            "Content-Type": "application/json",
            "User-Agent": "Locate-MIPA/2.0"
        },
        method="POST"
    )

    try:

        with urlopen(
            request,
            timeout=15,
            context=ssl.create_default_context()
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

            if not result.get("id"):
                raise RuntimeError(
                    "Resend tidak memberikan ID email."
                )

    except HTTPError as error:

        raise RuntimeError(
            f"Resend API gagal: HTTP {error.code}"
        ) from None

    except (URLError, TimeoutError):

        raise RuntimeError(
            "Koneksi ke layanan email gagal."
        ) from None

    return True


# ============================================
# 3. FUNGSI UTAMA PENGIRIMAN EMAIL
# ============================================


# ============================================
# PENGIRIMAN EMAIL MELALUI GMAIL API
# ============================================

def send_gmail_api_email(recipient, subject, body):

    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import AuthorizedSession

    if not all([
        Config.GMAIL_CLIENT_ID,
        Config.GMAIL_CLIENT_SECRET,
        Config.GMAIL_REFRESH_TOKEN,
        Config.GMAIL_SENDER_EMAIL
    ]):
        raise RuntimeError(
            "Konfigurasi Gmail API belum lengkap."
        )

    credentials = Credentials(
        token=None,
        refresh_token=Config.GMAIL_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=Config.GMAIL_CLIENT_ID,
        client_secret=Config.GMAIL_CLIENT_SECRET,
        scopes=[
            "https://www.googleapis.com/auth/gmail.send"
        ]
    )

    message = EmailMessage()

    message["From"] = formataddr(
        (
            Config.MAIL_SENDER_NAME,
            Config.GMAIL_SENDER_EMAIL
        )
    )

    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    raw = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("ascii")

    try:

        with AuthorizedSession(credentials) as session:

            response = session.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                json={"raw": raw},
                timeout=30
            )

            if not response.ok:
                raise RuntimeError(
                    f"Gmail API gagal: HTTP {response.status_code}"
                )

            if not response.json().get("id"):
                raise RuntimeError(
                    "Gmail API tidak memberikan ID email."
                )

    except RuntimeError:
        raise

    except Exception:
        raise RuntimeError(
            "Otorisasi atau koneksi Gmail API gagal."
        ) from None

    return True


def send_email(recipient, subject, body):

    provider = Config.MAIL_PROVIDER

    if provider == "gmail_api":

        return send_gmail_api_email(
            recipient,
            subject,
            body
        )


    if provider == "smtp":

        return send_smtp_email(
            recipient,
            subject,
            body
        )

    if provider == "resend":

        return send_resend_email(
            recipient,
            subject,
            body
        )

    raise RuntimeError(
        "MAIL_PROVIDER tidak didukung."
    )
