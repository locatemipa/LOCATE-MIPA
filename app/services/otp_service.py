# Layanan pembuatan dan verifikasi OTP LOCATE MIPA.

import secrets
import re

from app.core import bcrypt, mysql
from app.services.email_service import send_email


# Konfigurasi keamanan OTP.
OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60


# 01. Membuat dan mengirim OTP.
def create_otp(uid, email):
    conn = mysql.connection
    cur = conn.cursor()

    try:
        cur.execute(
            "SELECT id_user FROM app_user "
            "WHERE id_user=%s AND email=%s FOR UPDATE",
            (uid, email)
        )

        if not cur.fetchone():
            conn.rollback()
            return False

        # Membatasi pengiriman ulang OTP.
        cur.execute(
            """
            SELECT id_verifikasi
            FROM email_verification
            WHERE id_user=%s
            AND created_at >
                DATE_SUB(NOW(), INTERVAL 60 SECOND)
            LIMIT 1
            """,
            (uid,)
        )

        if cur.fetchone():
            conn.rollback()
            return False

        # Menghasilkan OTP enam digit.
        otp = f"{secrets.randbelow(1000000):06d}"

        otp_hash = bcrypt.generate_password_hash(
            otp
        ).decode()

        # Menonaktifkan OTP sebelumnya.
        cur.execute(
            """
            UPDATE email_verification
            SET used_at=NOW()
            WHERE id_user=%s AND used_at IS NULL
            """,
            (uid,)
        )

        # Menyimpan OTP dalam bentuk hash.
        cur.execute(
            """
            INSERT INTO email_verification
            (id_user, otp_hash, expired_at)
            VALUES (
                %s, %s,
                DATE_ADD(NOW(), INTERVAL 5 MINUTE)
            )
            """,
            (uid, otp_hash)
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()

    # Mengirim OTP melalui Gmail.
    subject = "Kode Verifikasi LOCATE MIPA"

    body = (
        "Halo, pengguna LOCATE MIPA!\n\n"
        f"Kode verifikasi email Anda: {otp}\n\n"
        "Kode berlaku selama 5 menit.\n"
        "Jangan bagikan kode kepada siapa pun.\n\n"
        "Salam,\n"
        "Tim LOCATE MIPA"
    )

    return send_email(email, subject, body)


# 02. Memeriksa OTP pengguna.
def verify_otp(uid, otp):
    if not re.fullmatch(r"[0-9]{6}", otp):
        return False, "OTP harus terdiri dari 6 angka."

    conn = mysql.connection
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT *,
                   expired_at <= NOW() AS kedaluwarsa
            FROM email_verification
            WHERE id_user=%s
            AND used_at IS NULL
            ORDER BY id_verifikasi DESC
            LIMIT 1
            FOR UPDATE
            """,
            (uid,)
        )

        data = cur.fetchone()

        if not data:
            conn.rollback()
            return False, "OTP tidak ditemukan."

        if data["kedaluwarsa"]:
            conn.rollback()
            return False, "OTP sudah kedaluwarsa."

        if data["percobaan_gagal"] >= OTP_MAX_ATTEMPTS:
            conn.rollback()
            return False, "Batas percobaan OTP tercapai."

        if not bcrypt.check_password_hash(
            data["otp_hash"], otp
        ):
            cur.execute(
                """
                UPDATE email_verification
                SET percobaan_gagal=percobaan_gagal+1
                WHERE id_verifikasi=%s
                """,
                (data["id_verifikasi"],)
            )

            conn.commit()
            return False, "Kode OTP tidak sesuai."

        # Menandai OTP telah digunakan.
        cur.execute(
            """
            UPDATE email_verification
            SET used_at=NOW()
            WHERE id_verifikasi=%s
            """,
            (data["id_verifikasi"],)
        )

        # Memperbarui status verifikasi pengguna.
        cur.execute(
            """
            UPDATE app_user
            SET email_terverifikasi=1,
                email_verified_at=NOW()
            WHERE id_user=%s
            """,
            (uid,)
        )

        conn.commit()
        return True, "Email berhasil diverifikasi."

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()