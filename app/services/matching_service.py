
# Layanan pencocokan otomatis LOCATE MIPA.

import re

from difflib import SequenceMatcher
from app.core import mysql
from app.services.common import query


# Ambang minimum rekomendasi.
MATCH_THRESHOLD = 50


# ==================================================
# 1. NORMALISASI DAN KEMIRIPAN TEKS
# ==================================================

def normalize(value):

    value = str(value or '').lower().strip()
    value = re.sub(r'[^\w\s]', ' ', value)

    return ' '.join(value.split())


def text_similarity(a, b):

    a = normalize(a)
    b = normalize(b)

    if not a or not b:
        return 0

    if a == b:
        return 1

    return SequenceMatcher(None, a, b).ratio()


# ==================================================
# 2. KEMIRIPAN TANGGAL
# ==================================================

def date_similarity(lost_date, found_date):

    if not lost_date or not found_date:
        return 0

    days = (found_date - lost_date).days

    # Tanggal tidak sesuai hanya mengurangi skor.
    if days < 0:
        return 0

    if days <= 1:
        return 1

    if days <= 3:
        return 0.8

    if days <= 7:
        return 0.6

    if days <= 14:
        return 0.4

    if days <= 30:
        return 0.2

    return 0


# ==================================================
# 3. PENGHITUNGAN SKOR KECOCOKAN
# ==================================================

def calculate_score(lost, found):

    # Tidak mencocokkan laporan milik pengguna sama.
    if lost['id_user'] == found['id_user']:
        return 0

    score = 0
    total_weight = 100

    # Nama barang: 30%.
    score += 30 * text_similarity(
        lost['nama_barang'],
        found['nama_barang']
    )

    # Kategori barang: 20%.
    # Perbedaan kategori tidak menggugurkan hasil.
    if lost['id_category'] == found['id_category']:
        score += 20

    # Merek barang: 20%.
    # Merek bersifat opsional.
    if normalize(lost.get('merek')) and normalize(found.get('merek')):

        score += 20 * text_similarity(
            lost['merek'],
            found['merek']
        )

    else:
        total_weight -= 20

    # Warna barang: 15%.
    score += 15 * text_similarity(
        lost['warna'],
        found['warna']
    )

    # Lokasi barang: 10%.
    score += 10 * text_similarity(
        lost.get('lokasi_text'),
        found.get('lokasi_text')
    )

    # Tanggal: 5%.
    score += 5 * date_similarity(
        lost['tanggal_hilang'],
        found['tanggal_temuan']
    )

    return min(
        100,
        max(0, round(score / total_weight * 100))
    )


# ==================================================
# 4. LABEL KECOCOKAN
# ==================================================

def match_label(score):

    if score >= 85:
        return 'sangat'

    if score >= 70:
        return 'tinggi'

    if score >= 50:
        return 'sedang'

    return 'rendah'


# ==================================================
# 5. PENYIMPANAN HASIL DAN NOTIFIKASI
# ==================================================

def save_match(lost, found, score):

    if score < MATCH_THRESHOLD:
        return False

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # Mengunci laporan kehilangan.
        cur.execute(
            """
            SELECT id_lost
            FROM lost_report
            WHERE id_lost = %s
            AND status_laporan = 'aktif'
            AND deleted_at IS NULL
            FOR UPDATE
            """,
            (lost['id_lost'],)
        )

        if not cur.fetchone():
            conn.rollback()
            return False

        # Memastikan laporan penemuan masih tersedia.
        cur.execute(
            """
            SELECT id_found
            FROM found_report
            WHERE id_found = %s
            AND status_laporan IN (
                'menunggu_penyerahan',
                'tersimpan'
            )
            AND deleted_at IS NULL
            FOR UPDATE
            """,
            (found['id_found'],)
        )

        if not cur.fetchone():
            conn.rollback()
            return False

        # Mencegah pencocokan dan notifikasi ganda.
        cur.execute(
            """
            SELECT id_match
            FROM match_result
            WHERE id_lost = %s
            AND id_found = %s
            LIMIT 1
            FOR UPDATE
            """,
            (
                lost['id_lost'],
                found['id_found']
            )
        )

        if cur.fetchone():
            conn.rollback()
            return False

        # Menyimpan hasil pencocokan.
        cur.execute(
            """
            INSERT INTO match_result
            (
                id_lost,
                id_found,
                skor_kecocokan,
                label_kecocokan,
                status_match
            )
            VALUES (
                %s,%s,%s,%s,'disarankan'
            )
            """,
            (
                lost['id_lost'],
                found['id_found'],
                score,
                match_label(score)
            )
        )

        mid = cur.lastrowid

        # Notifikasi kepada pelapor kehilangan.
        pesan_pemilik = (
            f"Barang yang mirip dengan "
            f"{lost['nama_barang']} ditemukan. "
            f"Skor kecocokan: {score}%. "
            f"Silakan periksa rekomendasi barang "
            f"pada dashboard dan ajukan klaim "
            f"jika sesuai."
        )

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
                lost['id_user'],
                'sistem',
                'Barang serupa ditemukan!',
                pesan_pemilik,
                'MATCH_RESULT',
                mid
            )
        )

        # Notifikasi kepada pelapor penemuan.
        pesan_penemu = (
            f"Terdapat laporan kehilangan "
            f"yang mirip dengan barang temuan "
            f"{found['nama_barang']}. "
            f"Skor kecocokan: {score}%. "
            f"Jika barang belum diserahkan, "
            f"silakan serahkan kepada pengelola "
            f"LOCATE MIPA."
        )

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
                'Laporan kehilangan serupa!',
                pesan_penemu,
                'MATCH_RESULT',
                mid
            )
        )

        conn.commit()

        return True

    except Exception:

        conn.rollback()
        raise

    finally:

        cur.close()


# ==================================================
# 6. PENCOCOKAN LAPORAN KEHILANGAN
# ==================================================

def match_lost_report(lid):

    lost = query(
        """
        SELECT *
        FROM lost_report
        WHERE id_lost = %s
        AND status_laporan = 'aktif'
        AND deleted_at IS NULL
        """,
        (lid,),
        True
    )

    if not lost:
        return 0

    # Tidak membatasi berdasarkan kategori dan tanggal.
    candidates = query(
        """
        SELECT *
        FROM found_report
        WHERE id_user <> %s
        AND status_laporan IN (
            'menunggu_penyerahan',
            'tersimpan'
        )
        AND deleted_at IS NULL
        """,
        (lost['id_user'],)
    )

    count = 0

    for found in candidates:

        score = calculate_score(lost, found)

        if save_match(lost, found, score):
            count += 1

    return count


# ==================================================
# 7. PENCOCOKAN LAPORAN PENEMUAN
# ==================================================

def match_found_report(fid):

    found = query(
        """
        SELECT *
        FROM found_report
        WHERE id_found = %s
        AND status_laporan IN (
            'menunggu_penyerahan',
            'tersimpan'
        )
        AND deleted_at IS NULL
        """,
        (fid,),
        True
    )

    if not found:
        return 0

    # Tidak membatasi berdasarkan kategori dan tanggal.
    candidates = query(
        """
        SELECT *
        FROM lost_report
        WHERE id_user <> %s
        AND status_laporan = 'aktif'
        AND deleted_at IS NULL
        """,
        (found['id_user'],)
    )

    count = 0

    for lost in candidates:

        score = calculate_score(lost, found)

        if save_match(lost, found, score):
            count += 1

    return count


# ==================================================
# 8. PENCOCOKAN LAPORAN LAMA
# ==================================================

def match_existing_reports():

    reports = query(
        """
        SELECT id_lost
        FROM lost_report
        WHERE status_laporan = 'aktif'
        AND deleted_at IS NULL
        """
    )

    total = 0

    for report in reports:

        total += match_lost_report(
            report['id_lost']
        )

    return total
