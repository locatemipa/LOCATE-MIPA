
# Layanan verifikasi pengambilan barang LOCATE MIPA.

import secrets
import re

from app.core import app, mysql


def verify_handover_ticket(
    nomor_tiket,
    kode,
    petugas_id,
    metode='otp',
    konfirmasi_fisik=False,
    catatan_serah=''
):

    nomor_tiket = str(nomor_tiket or '').strip()
    kode = str(kode or '').strip()
    metode = str(metode or '').strip().lower()
    catatan_serah = str(catatan_serah or '').strip()

    # ==========================================
    # 1. VALIDASI INPUT
    # ==========================================

    if not nomor_tiket or not kode:
        return False, 'Nomor tiket dan kode wajib diisi.'

    if metode not in ('otp', 'qr'):
        return False, 'Metode verifikasi tidak valid.'

    if konfirmasi_fisik is not True:
        return False, 'Konfirmasi serah terima fisik wajib dilakukan.'

    if len(catatan_serah) > 255:
        return False, 'Catatan maksimal 255 karakter.'

    if len(nomor_tiket) > 30 or len(kode) > 128:
        return False, 'Format tiket atau kode tidak valid.'

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # ==========================================
        # 2. VALIDASI PENGELOLA
        # ==========================================

        cur.execute("""
            SELECT id_user
            FROM app_user
            WHERE id_user = %s
            AND role = 'pengelola'
            AND status_akun = 'aktif'
        """, (petugas_id,))

        if not cur.fetchone():
            raise ValueError(
                'Pengelola tidak memiliki akses verifikasi.'
            )

        # ==========================================
        # 3. MENCARI REFERENSI TIKET
        # ==========================================

        cur.execute("""
            SELECT
                h.id_handover,
                h.id_claim,
                c.id_found
            FROM handover h
            JOIN claim c
                ON c.id_claim = h.id_claim
            WHERE h.nomor_tiket = %s
        """, (nomor_tiket,))

        ref = cur.fetchone()

        if not ref:
            raise ValueError(
                'Tiket pengambilan tidak ditemukan.'
            )

        # ==========================================
        # 4. MENGUNCI DATA BARANG
        # ==========================================

        cur.execute("""
            SELECT *
            FROM found_report
            WHERE id_found = %s
            AND deleted_at IS NULL
            FOR UPDATE
        """, (ref['id_found'],))

        found = cur.fetchone()

        if not found:
            raise ValueError('Barang tidak tersedia.')

        # ==========================================
        # 5. MENGUNCI DATA KLAIM
        # ==========================================

        cur.execute("""
            SELECT *
            FROM claim
            WHERE id_claim = %s
            FOR UPDATE
        """, (ref['id_claim'],))

        claim = cur.fetchone()

        if not claim:
            raise ValueError('Data klaim tidak ditemukan.')

        if claim['id_found'] != found['id_found']:
            raise ValueError('Referensi barang tidak sesuai.')

        # ==========================================
        # 6. MENGUNCI DATA TIKET
        # ==========================================

        cur.execute("""
            SELECT
                *,
                (berlaku_hingga <= NOW()) AS expired
            FROM handover
            WHERE id_handover = %s
            FOR UPDATE
        """, (ref['id_handover'],))

        ticket = cur.fetchone()

        if not ticket:
            raise ValueError('Tiket tidak ditemukan.')

        if ticket['id_claim'] != claim['id_claim']:
            raise ValueError('Referensi klaim tidak sesuai.')

        if ticket['status_tiket'] == 'digunakan':
            raise ValueError('Tiket sudah pernah digunakan.')

        if ticket['status_tiket'] != 'aktif':
            raise ValueError('Tiket tidak lagi aktif.')

        # ==========================================
        # 7. VALIDASI MASA BERLAKU
        # ==========================================

        if ticket['expired']:

            cur.execute("""
                UPDATE handover
                SET status_tiket = 'kedaluwarsa'
                WHERE id_handover = %s
            """, (ticket['id_handover'],))

            conn.commit()

            return False, 'Tiket pengambilan telah kedaluwarsa.'

        if ticket['jumlah_salah'] >= 5:

            cur.execute("""
                UPDATE handover
                SET status_tiket = 'terkunci'
                WHERE id_handover = %s
            """, (ticket['id_handover'],))

            conn.commit()

            return False, 'Tiket terkunci.'

        # ==========================================
        # 8. VALIDASI STATUS BARANG DAN KLAIM
        # ==========================================

        if claim['status_klaim'] != 'disetujui':
            raise ValueError('Klaim belum disetujui.')

        if claim['hasil_verifikasi'] != 'lolos':
            raise ValueError(
                'Klaim belum lolos verifikasi kepemilikan.'
            )

        if found['status_laporan'] != 'dalam_klaim':
            raise ValueError(
                'Barang tidak tersedia untuk pengambilan.'
            )

        if not found['tanggal_diterima']:
            raise ValueError(
                'Penerimaan fisik barang belum tercatat.'
            )

        if claim['id_user'] == found['id_user']:
            raise ValueError(
                'Penemu tidak dapat mengklaim barang sendiri.'
            )

        # ==========================================
        # 9. VERIFIKASI OTP ATAU QR
        # ==========================================

        kode_valid = False

        if metode == 'otp':

            if re.fullmatch(r'[0-9]{6}', kode):

                kode_valid = secrets.compare_digest(
                    kode.encode('utf-8'),
                    str(ticket['kode_otp']).encode('utf-8')
                )

        elif metode == 'qr':

            kode_valid = secrets.compare_digest(
                kode.encode('utf-8'),
                str(ticket['qr_token']).encode('utf-8')
            )

        # ==========================================
        # 10. PENANGANAN KODE SALAH
        # ==========================================

        if not kode_valid:

            jumlah_salah = min(
                ticket['jumlah_salah'] + 1,
                5
            )

            status_baru = (
                'terkunci'
                if jumlah_salah >= 5
                else 'aktif'
            )

            cur.execute("""
                UPDATE handover
                SET jumlah_salah = %s,
                    status_tiket = %s
                WHERE id_handover = %s
            """, (
                jumlah_salah,
                status_baru,
                ticket['id_handover']
            ))

            conn.commit()

            if status_baru == 'terkunci':

                return False, (
                    'Kode salah sebanyak lima kali. '
                    'Tiket pengambilan terkunci.'
                )

            return False, (
                f'Kode tidak sesuai. '
                f'Sisa percobaan: {5 - jumlah_salah}.'
            )

        # Validasi laporan kehilangan yang secara eksplisit terhubung.
        lost = None
        if claim['id_match'] is not None:
            cur.execute("""
                SELECT m.id_match, m.id_found, l.id_lost,
                       l.id_user, l.status_laporan, l.deleted_at
                FROM match_result m
                JOIN lost_report l ON l.id_lost = m.id_lost
                WHERE m.id_match = %s
                FOR UPDATE
            """, (claim['id_match'],))
            lost = cur.fetchone()
            if (not lost or lost['id_found'] != found['id_found']
                    or lost['id_user'] != claim['id_user']
                    or lost['deleted_at'] is not None
                    or lost['status_laporan'] not in
                    ('aktif', 'berpotensi_cocok')):
                raise ValueError('Hubungan laporan kehilangan tidak valid atau tidak aktif. Periksa klaim sebelum serah terima.')

        # ==========================================
        # 11. MENYELESAIKAN TIKET PENGAMBILAN
        # ==========================================

        cur.execute("""
            UPDATE handover
            SET status_tiket = 'digunakan',
                id_petugas = %s,
                waktu_serah = NOW(),
                catatan_serah = %s
            WHERE id_handover = %s
        """, (
            petugas_id,
            catatan_serah or 'Barang diserahkan kepada pemilik.',
            ticket['id_handover']
        ))

        # ==========================================
        # 12. MENYELESAIKAN KLAIM
        # ==========================================

        cur.execute("""
            UPDATE claim
            SET status_klaim = 'selesai'
            WHERE id_claim = %s
        """, (claim['id_claim'],))

        # ==========================================
        # 13. MEMPERBARUI STATUS BARANG
        # ==========================================

        cur.execute("""
            UPDATE found_report
            SET status_laporan = 'dikembalikan'
            WHERE id_found = %s
        """, (found['id_found'],))

        # ==========================================
        # 14. MENCATAT RIWAYAT STATUS
        # ==========================================

        cur.execute("""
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
                'dalam_klaim',
                'dikembalikan',
                %s,
                %s
            )
        """, (
            found['id_found'],
            'Barang berhasil diserahkan kepada pemilik.',
            petugas_id
        ))

        # Sinkronisasi laporan kehilangan dan rekomendasi matching.
        if lost is not None:
            cur.execute("""
                UPDATE lost_report
                SET status_laporan = 'dikembalikan'
                WHERE id_lost = %s
            """, (lost['id_lost'],))
            cur.execute("""
                INSERT INTO status_history
                    (id_lost, status_lama, status_baru, alasan, id_pengubah)
                VALUES (%s, %s, 'dikembalikan', %s, %s)
            """, (lost['id_lost'], lost['status_laporan'],
                  'Barang berhasil diserahkan kepada pemilik.', petugas_id))
            cur.execute("""
                UPDATE match_result SET status_match = 'selesai'
                WHERE id_match = %s
            """, (claim['id_match'],))
            cur.execute("""
                UPDATE match_result SET status_match = 'ditutup'
                WHERE id_lost = %s AND status_match = 'disarankan'
            """, (lost['id_lost'],))

        cur.execute("""
            UPDATE match_result SET status_match = 'ditutup'
            WHERE id_found = %s AND status_match = 'disarankan'
        """, (found['id_found'],))

        # ==========================================
        # 15. NOTIFIKASI PEMILIK
        # ==========================================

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
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            claim['id_user'],
            'sistem',
            'Pengambilan barang berhasil',
            (
                f"Barang {found['nama_barang']} "
                "telah berhasil dikembalikan kepadamu. "
                "Terima kasih telah menggunakan LOCATE MIPA."
            ),
            'CLAIM',
            claim['id_claim']
        ))

        # ==========================================
        # 16. NOTIFIKASI PENEMU
        # ==========================================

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
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            found['id_user'],
            'sistem',
            'Barang berhasil dikembalikan',
            (
                f"Barang {found['nama_barang']} "
                "yang kamu temukan telah dikembalikan "
                "kepada pemiliknya. Terima kasih atas bantuanmu."
            ),
            'FOUND_REPORT',
            found['id_found']
        ))

        # ==========================================
        # 17. AUDIT LOG
        # ==========================================

        cur.execute("""
            INSERT INTO audit_log
            (
                id_user,
                aksi,
                entitas,
                id_entitas,
                keterangan
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            petugas_id,
            'pengembalian_barang',
            'HANDOVER',
            ticket['id_handover'],
            (
                f"Pengambilan barang berhasil. "
                f"Metode verifikasi: {metode.upper()}."
            )
        ))

        # ==========================================
        # 18. MENYELESAIKAN TRANSAKSI
        # ==========================================

        conn.commit()

        return True, (
            'Verifikasi berhasil. '
            'Barang telah dikembalikan kepada pemilik.'
        )

    except ValueError as e:

        conn.rollback()

        return False, str(e)

    except Exception:

        conn.rollback()

        app.logger.exception(
            'Proses pengembalian barang gagal.'
        )

        return False, (
            'Terjadi kesalahan saat memproses '
            'pengambilan barang.'
        )

    finally:

        cur.close()
