# ============================================
# LOCATE MIPA - LAYANAN PENGIRIMAN EMAIL
# ============================================

import smtplib
import ssl
import json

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

def send_email(recipient, subject, body):

    provider = Config.MAIL_PROVIDER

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
