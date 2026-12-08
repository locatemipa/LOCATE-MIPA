# Layanan tiket penyerahan barang LOCATE MIPA.

import secrets
import hashlib

from app.core import mysql, bcrypt


DEPOSIT_VALID_DAYS = 7
MAX_DEPOSIT_ATTEMPTS = 5


# Membuat OTP enam digit.
def generate_otp():
    return f'{secrets.randbelow(1000000):06d}'


# Membuat token QR yang unik.
def generate_qr_token():
    return secrets.token_urlsafe(32)


# Membuat hash token QR.
def hash_qr_token(token):
    return hashlib.sha256(
        token.encode('utf-8')
    ).hexdigest()


# Menerbitkan tiket penyerahan barang.
def create_deposit_ticket(found_id, user_id):

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # Memastikan laporan milik penemu
        # dan barang belum diserahkan.
        cur.execute(
            """
            SELECT id_found
            FROM found_report
            WHERE id_found=%s
            AND id_user=%s
            AND status_laporan='menunggu_penyerahan'
            AND deleted_at IS NULL
            FOR UPDATE
            """,
            (found_id, user_id)
        )

        if not cur.fetchone():
            raise ValueError(
                'Laporan penemuan tidak tersedia.'
            )

        # Mencegah penerbitan tiket ganda.
        cur.execute(
            """
            SELECT id_deposit
            FROM deposit_ticket
            WHERE id_found=%s
            """,
            (found_id,)
        )

        if cur.fetchone():
            conn.rollback()
            return None

        otp = generate_otp()
        qr_token = generate_qr_token()

        otp_hash = bcrypt.generate_password_hash(
            otp
        ).decode('utf-8')

        qr_hash = hash_qr_token(qr_token)

        nomor_tiket = f'LM-D-{found_id:08d}'

        cur.execute(
            """
            INSERT INTO deposit_ticket
            (
                id_found,
                nomor_tiket,
                kode_otp_hash,
                qr_token_hash,
                berlaku_hingga,
                status_tiket
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                DATE_ADD(NOW(), INTERVAL 7 DAY),
                'aktif'
            )
            """,
            (
                found_id,
                nomor_tiket,
                otp_hash,
                qr_hash
            )
        )

        deposit_id = cur.lastrowid

        # Notifikasi kepada penemu.
        cur.execute(
            """
            INSERT INTO notification
            (
                id_user,
                tipe_notif,
                judul,
                pesan,
                tipe_referensi,
                id_referensi
            )
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (
                user_id,
                'sistem',
                'Tiket penyerahan diterbitkan',
                'Segera serahkan barang kepada '
                'pengelola LOCATE MIPA dalam '
                'waktu tujuh hari.',
                'DEPOSIT_TICKET',
                deposit_id
            )
        )

        # Notifikasi kepada seluruh pengelola aktif.
        cur.execute("""
            INSERT INTO notification
            (
                id_user,
                tipe_notif,
                judul,
                pesan,
                tipe_referensi,
                id_referensi
            )
            SELECT
                a.id_user,
                'sistem',
                'Penemuan barang baru',
                CONCAT(
                    u.nama_lengkap,
                    ' melaporkan penemuan barang ',
                    f.nama_barang,
                    '. Barang menunggu penyerahan fisik. ',
                    'Nomor tiket: ',
                    %s
                ),
                'DEPOSIT_TICKET',
                %s
            FROM app_user a
            JOIN found_report f
                ON f.id_found = %s
            JOIN app_user u
                ON u.id_user = f.id_user
            WHERE a.role = 'pengelola'
            AND a.status_akun = 'aktif'
        """, (
            nomor_tiket,
            deposit_id,
            found_id
        ))

        conn.commit()

        return {
            'id_deposit': deposit_id,
            'id_found': found_id,
            'nomor_tiket': nomor_tiket,
            'kode_otp': otp,
            'qr_token': qr_token
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()


# Verifikasi penerimaan barang oleh pengelola.
def verify_deposit_ticket(
    nomor_tiket,
    kode,
    petugas_id,
    lokasi_simpan,
    metode='otp'
):

    nomor_tiket = str(nomor_tiket or '').strip()
    kode = str(kode or '').strip()
    lokasi_simpan = str(lokasi_simpan or '').strip()

    if metode not in ('otp', 'qr'):
        return False, 'Metode verifikasi tidak valid.'

    if not nomor_tiket or not kode:
        return False, 'Nomor tiket dan kode wajib diisi.'

    if not lokasi_simpan or len(lokasi_simpan) > 100:
        return False, 'Lokasi penyimpanan tidak valid.'

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # Memastikan petugas merupakan pengelola aktif.
        cur.execute(
            """
            SELECT id_user
            FROM app_user
            WHERE id_user=%s
            AND role='pengelola'
            AND status_akun='aktif'
            """,
            (petugas_id,)
        )

        if not cur.fetchone():
            conn.rollback()
            return False, 'Akses tidak diizinkan.'

        # Mencari laporan berdasarkan nomor tiket.
        cur.execute(
            """
            SELECT id_found
            FROM deposit_ticket
            WHERE nomor_tiket=%s
            """,
            (nomor_tiket,)
        )

        ref = cur.fetchone()

        if not ref:
            conn.rollback()
            return False, 'Tiket tidak ditemukan.'

        # Mengunci laporan penemuan.
        cur.execute(
            """
            SELECT *
            FROM found_report
            WHERE id_found=%s
            AND deleted_at IS NULL
            FOR UPDATE
            """,
            (ref['id_found'],)
        )

        found = cur.fetchone()

        if not found:
            conn.rollback()
            return False, 'Laporan tidak tersedia.'

        if found['status_laporan'] != 'menunggu_penyerahan':
            conn.rollback()
            return False, 'Barang tidak menunggu penyerahan.'

        # Mengunci tiket penyerahan.
        cur.execute(
            """
            SELECT *,
                (berlaku_hingga <= NOW()) AS expired
            FROM deposit_ticket
            WHERE nomor_tiket=%s
            FOR UPDATE
            """,
            (nomor_tiket,)
        )

        ticket = cur.fetchone()

        if not ticket:
            conn.rollback()
            return False, 'Tiket tidak ditemukan.'

        if ticket['status_tiket'] != 'aktif':
            conn.rollback()
            return False, 'Tiket sudah tidak aktif.'

        # Memeriksa masa berlaku.
        if ticket['expired']:

            cur.execute(
                """
                UPDATE deposit_ticket
                SET status_tiket='kedaluwarsa'
                WHERE id_deposit=%s
                """,
                (ticket['id_deposit'],)
            )

            conn.commit()
            return False, 'Tiket telah kedaluwarsa.'

        # Memeriksa batas percobaan.
        if ticket['jumlah_salah'] >= MAX_DEPOSIT_ATTEMPTS:

            cur.execute(
                """
                UPDATE deposit_ticket
                SET status_tiket='terkunci'
                WHERE id_deposit=%s
                """,
                (ticket['id_deposit'],)
            )

            conn.commit()
            return False, 'Tiket terkunci.'

        # Memvalidasi OTP atau token QR.
        if metode == 'otp':

            valid = (
                len(kode) == 6
                and kode.isascii()
                and kode.isdigit()
                and bcrypt.check_password_hash(
                    ticket['kode_otp_hash'],
                    kode
                )
            )

        else:

            valid = secrets.compare_digest(
                hash_qr_token(kode),
                ticket['qr_token_hash']
            )

        # Mencatat percobaan yang salah.
        if not valid:

            jumlah_salah = ticket['jumlah_salah'] + 1

            status = (
                'terkunci'
                if jumlah_salah >= MAX_DEPOSIT_ATTEMPTS
                else 'aktif'
            )

            cur.execute(
                """
                UPDATE deposit_ticket
                SET jumlah_salah=%s,
                    status_tiket=%s
                WHERE id_deposit=%s
                """,
                (
                    jumlah_salah,
                    status,
                    ticket['id_deposit']
                )
            )

            conn.commit()

            return False, (
                'Kode tidak sesuai. '
                f'Sisa percobaan: '
                f'{MAX_DEPOSIT_ATTEMPTS - jumlah_salah}.'
            )

        # Menandai tiket telah digunakan.
        cur.execute(
            """
            UPDATE deposit_ticket
            SET status_tiket='digunakan',
                id_petugas=%s,
                waktu_serah=NOW(),
                catatan_serah=%s
            WHERE id_deposit=%s
            """,
            (
                petugas_id,
                'Barang diterima secara fisik.',
                ticket['id_deposit']
            )
        )

        # Memperbarui status barang.
        cur.execute(
            """
            UPDATE found_report
            SET status_laporan='tersimpan',
                id_penerima=%s,
                lokasi_simpan=%s,
                tanggal_diterima=NOW()
            WHERE id_found=%s
            """,
            (
                petugas_id,
                lokasi_simpan,
                found['id_found']
            )
        )

        # Mencatat riwayat perubahan status.
        cur.execute(
            """
            INSERT INTO status_history
            (
                id_found,
                status_lama,
                status_baru,
                alasan,
                id_pengubah
            )
            VALUES (
                %s,
                'menunggu_penyerahan',
                'tersimpan',
                %s,
                %s
            )
            """,
            (
                found['id_found'],
                'Barang diterima dan diverifikasi pengelola.',
                petugas_id
            )
        )

        # Notifikasi kepada penemu barang.
        cur.execute(
            """
            INSERT INTO notification
            (
                id_user,
                tipe_notif,
                judul,
                pesan,
                tipe_referensi,
                id_referensi
            )
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (
                found['id_user'],
                'sistem',
                'Penyerahan barang berhasil',
                f"Barang {found['nama_barang']} telah "
                "diterima oleh pengelola LOCATE MIPA. "
                "Terima kasih telah membantu.",
                'FOUND_REPORT',
                found['id_found']
            )
        )

        # Mencari pelapor kehilangan yang cocok.
        cur.execute(
            """
            SELECT
                m.id_match,
                m.skor_kecocokan,
                l.id_user
            FROM match_result m
            JOIN lost_report l
                ON l.id_lost=m.id_lost
            WHERE m.id_found=%s
            AND m.status_match='disarankan'
            AND l.status_laporan='aktif'
            AND l.deleted_at IS NULL
            AND l.id_user<>%s
            ORDER BY m.skor_kecocokan DESC
            """,
            (
                found['id_found'],
                found['id_user']
            )
        )

        matches = cur.fetchall()

        # Notifikasi kepada calon pemilik barang.
        for match in matches:

            cur.execute(
                """
                INSERT INTO notification
                (
                    id_user,
                    tipe_notif,
                    judul,
                    pesan,
                    tipe_referensi,
                    id_referensi
                )
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                (
                    match['id_user'],
                    'sistem',
                    'Barang serupa siap diklaim',
                    f"Barang {found['nama_barang']} "
                    "telah diterima pengelola. "
                    f"Skor kecocokan: "
                    f"{match['skor_kecocokan']}%. "
                    "Silakan periksa dan ajukan klaim "
                    "jika barang tersebut milikmu.",
                    'MATCH_RESULT',
                    match['id_match']
                )
            )

        conn.commit()

        return True, 'Penyerahan barang berhasil diverifikasi.'

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()


# Penerbitan ulang kode tiket penyerahan.
def regenerate_deposit_ticket(deposit_id, user_id):

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # Memastikan tiket milik pengguna.
        cur.execute(
            """
            SELECT
                d.id_deposit,
                d.nomor_tiket,
                d.status_tiket,
                d.berlaku_hingga,
                d.berlaku_hingga > NOW() AS masih_berlaku,
                f.id_found,
                f.status_laporan
            FROM deposit_ticket d
            JOIN found_report f
                ON f.id_found = d.id_found
            WHERE d.id_deposit = %s
            AND f.id_user = %s
            AND f.deleted_at IS NULL
            FOR UPDATE
            """,
            (deposit_id, user_id)
        )

        ticket = cur.fetchone()

        if not ticket:
            raise ValueError(
                'Tiket tidak ditemukan.'
            )

        if ticket['status_laporan'] != 'menunggu_penyerahan':
            raise ValueError(
                'Barang tidak lagi menunggu penyerahan.'
            )

        if ticket['status_tiket'] != 'aktif':
            raise ValueError(
                'Hubungi pengelola untuk mengaktifkan kembali tiket.'
            )

        if not ticket['masih_berlaku']:
            raise ValueError(
                'Tiket kedaluwarsa. Silakan hubungi pengelola.'
            )

        # Membuat kode baru.
        otp = generate_otp()
        qr_token = generate_qr_token()

        otp_hash = bcrypt.generate_password_hash(
            otp
        ).decode('utf-8')

        qr_hash = hash_qr_token(qr_token)

        # Mengganti kode tanpa memperpanjang
        # masa berlaku atau mereset percobaan gagal.
        cur.execute(
            """
            UPDATE deposit_ticket
            SET kode_otp_hash = %s,
                qr_token_hash = %s
            WHERE id_deposit = %s
            """,
            (
                otp_hash,
                qr_hash,
                deposit_id
            )
        )

        conn.commit()

        return {
            'id_deposit': deposit_id,
            'id_found': ticket['id_found'],
            'nomor_tiket': ticket['nomor_tiket'],
            'kode_otp': otp,
            'qr_token': qr_token,
            'berlaku_hingga': ticket['berlaku_hingga']
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()


