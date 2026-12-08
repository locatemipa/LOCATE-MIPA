
# Layanan reset kata sandi LOCATE MIPA.

import secrets
import hashlib

from app.core import mysql, bcrypt


def hash_token(token):
    return hashlib.sha256(
        token.encode('utf-8')
    ).hexdigest()


def create_reset_token(uid):
    conn = mysql.connection
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id_user FROM app_user
            WHERE id_user=%s FOR UPDATE
            """,
            (uid,)
        )

        if not cur.fetchone():
            conn.rollback()
            return None

        cur.execute(
            """
            SELECT id_reset FROM password_reset
            WHERE id_user=%s
            AND created_at >
                DATE_SUB(NOW(), INTERVAL 60 SECOND)
            LIMIT 1
            """,
            (uid,)
        )

        if cur.fetchone():
            conn.rollback()
            return None

        token = secrets.token_urlsafe(32)
        token_hash = hash_token(token)

        cur.execute(
            """
            UPDATE password_reset
            SET used_at=NOW()
            WHERE id_user=%s
            AND used_at IS NULL
            """,
            (uid,)
        )

        cur.execute(
            """
            INSERT INTO password_reset
            (id_user, token_hash, expired_at)
            VALUES (
                %s, %s,
                DATE_ADD(NOW(), INTERVAL 15 MINUTE)
            )
            """,
            (uid, token_hash)
        )

        conn.commit()
        return token

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()


def validate_reset_token(token):
    cur = mysql.connection.cursor()

    try:
        cur.execute(
            """
            SELECT id_reset, id_user
            FROM password_reset
            WHERE token_hash=%s
            AND used_at IS NULL
            AND expired_at > NOW()
            LIMIT 1
            """,
            (hash_token(token),)
        )

        return cur.fetchone()

    finally:
        cur.close()


def reset_user_password(token, password):
    if len(password) < 8:
        return False

    if len(password.encode('utf-8')) > 72:
        return False

    conn = mysql.connection
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id_user FROM password_reset
            WHERE token_hash=%s
            LIMIT 1
            """,
            (hash_token(token),)
        )

        data = cur.fetchone()

        if not data:
            conn.rollback()
            return False

        uid = data['id_user']

        cur.execute(
            """
            SELECT id_user FROM app_user
            WHERE id_user=%s
            AND status_akun='aktif'
            AND email_terverifikasi=1
            FOR UPDATE
            """,
            (uid,)
        )

        if not cur.fetchone():
            conn.rollback()
            return False

        cur.execute(
            """
            SELECT id_reset FROM password_reset
            WHERE token_hash=%s
            AND id_user=%s
            AND used_at IS NULL
            AND expired_at > NOW()
            FOR UPDATE
            """,
            (hash_token(token), uid)
        )

        if not cur.fetchone():
            conn.rollback()
            return False

        password_hash = bcrypt.generate_password_hash(
            password
        ).decode()

        cur.execute(
            """
            UPDATE app_user
            SET password_hash=%s,
                percobaan_gagal=0,
                terkunci_hingga=NULL
            WHERE id_user=%s
            """,
            (password_hash, uid)
        )

        cur.execute(
            """
            UPDATE password_reset
            SET used_at=NOW()
            WHERE id_user=%s
            AND used_at IS NULL
            """,
            (uid,)
        )

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()
