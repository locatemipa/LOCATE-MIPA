# Modul halaman pengelola — setiap fungsi menangani satu endpoint.
from app.core import app, mysql, bcrypt, os, re, secrets, string, datetime, date, timedelta, render_template, request, redirect, url_for, session, flash, abort, traceback
from app.services.common import query, execute, audit, notify, login_required, form_data, save_uploaded_photo, save_claim_evidence
from app.services.deposit_service import verify_deposit_ticket
from flask import send_from_directory
from pathlib import Path
from app.services.handover_service import verify_handover_ticket

# Halaman penerimaan barang oleh pengelola.
@app.route('/admin/penerimaan')
@login_required('pengelola')
def admin_deposits():

    deposits = query("""
        SELECT
            f.id_found,
            f.nama_barang,
            f.merek,
            f.warna,
            f.foto,
            f.tanggal_temuan,
            f.status_laporan,
            u.nama_lengkap AS nama_penemu,
            s.nama_tempat,
            d.id_deposit,
            d.nomor_tiket,
            d.berlaku_hingga,
            d.jumlah_salah,
            CASE
                WHEN d.status_tiket = 'aktif'
                AND d.berlaku_hingga <= NOW()
                THEN 'kedaluwarsa'
                ELSE d.status_tiket
            END AS status_tiket
        FROM found_report f
        JOIN app_user u
            ON u.id_user = f.id_user
        JOIN service_point s
            ON s.id_service_point = f.id_service_point
        LEFT JOIN deposit_ticket d
            ON d.id_found = f.id_found
        WHERE f.status_laporan = 'menunggu_penyerahan'
        AND f.deleted_at IS NULL
        ORDER BY f.created_at DESC
    """)

    return render_template(
        'pengelola/deposits.html',
        deposits=deposits
    )


# Proses verifikasi penerimaan barang.
@app.route('/admin/penerimaan/verifikasi', methods=['POST'])
@login_required('pengelola')
def admin_verify_deposit():

    nomor_tiket = request.form.get(
        'nomor_tiket', ''
    ).strip()

    kode = request.form.get(
        'kode', ''
    ).strip()

    metode = request.form.get(
        'metode', 'otp'
    )

    lokasi_simpan = request.form.get(
        'lokasi_simpan', ''
    ).strip()

    konfirmasi = request.form.get(
        'konfirmasi_fisik'
    )

    if konfirmasi != '1':
        flash(
            'Pastikan barang telah diterima secara fisik.',
            'warning'
        )
        return redirect(url_for('admin_deposits'))

    try:

        berhasil, pesan = verify_deposit_ticket(
            nomor_tiket=nomor_tiket,
            kode=kode,
            petugas_id=session['uid'],
            lokasi_simpan=lokasi_simpan,
            metode=metode
        )

        flash(
            pesan,
            'success' if berhasil else 'warning'
        )

    except Exception:

        app.logger.exception(
            'Verifikasi penerimaan barang gagal.'
        )

        flash(
            'Terjadi kesalahan saat memverifikasi barang.',
            'danger'
        )

    return redirect(url_for('admin_deposits'))

# Halaman / proses: admin_dashboard
@app.route('/admin')
@login_required('pengelola')
def admin_dashboard():
    stats = {t: query(f'SELECT COUNT(*) n FROM {t.lower()}', one=True)['n'] for t in ['APP_USER', 'LOST_REPORT', 'FOUND_REPORT', 'CLAIM']}
    claims = query('SELECT c.id_claim,c.status_klaim,c.created_at,f.nama_barang,u.nama_lengkap\n       FROM claim c JOIN found_report f ON f.id_found=c.id_found JOIN app_user u ON u.id_user=c.id_user\n       ORDER BY CASE WHEN c.status_klaim IN (\'diajukan\',\'perlu_tinjauan\') THEN 0 ELSE 1 END, c.created_at DESC LIMIT 12')
    return render_template('pengelola/dashboard.html', stats=stats, claims=claims)



# Halaman / proses: admin_claim
@app.route('/admin/klaim/<int:cid>', methods=['POST'])
@login_required('pengelola')
def admin_claim(cid):

    decision = request.form.get('decision', '')
    hasil_ciri = request.form.get('hasil_ciri', '')
    hasil_bukti = request.form.get('hasil_bukti', '')
    hasil_verifikasi = request.form.get('hasil_verifikasi', '')
    catatan = request.form.get('catatan', '').strip()
    konfirmasi = request.form.get('konfirmasi_verifikasi')
    hubungan = request.form.get('hubungan_laporan', '')
    petugas_id = session['uid']

    # Validasi formulir pemeriksaan.
    keputusan_valid = {
        'disetujui': 'lolos',
        'perlu_tinjauan': 'perlu_tinjauan',
        'ditolak': 'tidak_lolos'
    }

    def kembali():
        return redirect(
            url_for('admin_claim_detail', cid=cid)
        )

    if decision not in keputusan_valid:
        abort(400)

    if hasil_ciri not in (
        'sesuai',
        'tidak_sesuai',
        'belum_meyakinkan'
    ):
        flash('Pemeriksaan ciri privat wajib diisi.', 'warning')
        return kembali()

    if hasil_bukti not in (
        'mendukung',
        'tidak_mendukung',
        'tidak_tersedia'
    ):
        flash('Pemeriksaan bukti wajib diisi.', 'warning')
        return kembali()

    if hasil_verifikasi != keputusan_valid[decision]:
        flash(
            'Keputusan tidak sesuai dengan hasil verifikasi.',
            'warning'
        )
        return kembali()

    if not catatan or len(catatan) > 1000:
        flash(
            'Catatan pemeriksaan wajib diisi, maksimal 1000 karakter.',
            'warning'
        )
        return kembali()

    if konfirmasi != '1':
        flash(
            'Konfirmasi pemeriksaan kepemilikan wajib dilakukan.',
            'warning'
        )
        return kembali()

    if decision == 'disetujui':

        if hasil_ciri != 'sesuai':
            flash(
                'Ciri privat belum sesuai. Klaim belum dapat disetujui.',
                'warning'
            )
            return kembali()

        if hasil_bukti == 'tidak_mendukung':
            flash(
                'Bukti kepemilikan tidak mendukung pengajuan klaim.',
                'warning'
            )
            return kembali()

    conn = mysql.connection
    cur = conn.cursor()

    try:

        # Mengambil referensi barang.
        cur.execute("""
            SELECT id_found
            FROM claim
            WHERE id_claim = %s
        """, (cid,))

        ref = cur.fetchone()

        if not ref:
            raise ValueError('Klaim tidak ditemukan.')

        # Mengunci data barang.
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

        # Mengunci data klaim.
        cur.execute("""
            SELECT *
            FROM claim
            WHERE id_claim = %s
            FOR UPDATE
        """, (cid,))

        claim = cur.fetchone()

        if not claim:
            raise ValueError('Klaim tidak ditemukan.')

        if claim['status_klaim'] not in (
            'diajukan',
            'perlu_tinjauan'
        ):
            raise ValueError('Klaim telah diproses.')

        # Memastikan penilaian bukti sesuai data.
        if claim['bukti_alternatif']:

            if hasil_bukti == 'tidak_tersedia':
                raise ValueError(
                    'Lampiran bukti tersedia dan wajib diperiksa.'
                )

        elif hasil_bukti != 'tidak_tersedia':

            raise ValueError(
                'Tidak ada lampiran bukti kepemilikan.'
            )

        # Validasi hubungan laporan secara eksplisit sebelum persetujuan.
        if decision == 'disetujui':
            if claim['id_match'] is None:
                if hubungan != 'tanpa_laporan':
                    raise ValueError('Konfirmasi klaim tanpa laporan terkait diperlukan.')
            else:
                if hubungan != 'sesuai':
                    raise ValueError('Hubungan laporan harus diverifikasi sebelum persetujuan.')
                cur.execute("""
                    SELECT m.id_match FROM match_result m
                    JOIN lost_report l ON l.id_lost=m.id_lost
                    WHERE m.id_match=%s AND m.id_found=%s AND l.id_user=%s
                    AND l.deleted_at IS NULL
                    AND l.status_laporan IN ('aktif','berpotensi_cocok')
                    AND m.status_match='disarankan' FOR UPDATE
                """, (claim['id_match'], found['id_found'], claim['id_user']))
                if not cur.fetchone():
                    raise ValueError('Hubungan laporan tidak valid atau tidak aktif.')

        # Menyusun catatan pemeriksaan.
        catatan_lengkap = (
            f"Hasil pemeriksaan ciri privat: "
            f"{hasil_ciri.replace('_', ' ')}\n"
            f"Hasil pemeriksaan bukti: "
            f"{hasil_bukti.replace('_', ' ')}\n"
            f"Kesimpulan verifikasi: "
            f"{hasil_verifikasi.replace('_', ' ')}\n\n"
            f"Hubungan laporan: {hubungan or 'belum diperiksa'}\n"
            f"Catatan pengelola:\n{catatan}"
        )

        # ==========================================
        # KLAIM DISETUJUI
        # ==========================================

        if decision == 'disetujui':

            if found['status_laporan'] != 'tersimpan':
                raise ValueError(
                    'Barang belum tersedia untuk diklaim.'
                )

            if not found['tanggal_diterima']:
                raise ValueError(
                    'Penerimaan fisik barang belum tercatat.'
                )

            if claim['id_user'] == found['id_user']:
                raise ValueError(
                    'Penemu tidak dapat mengklaim barang sendiri.'
                )

            # Memastikan tiket penyerahan telah digunakan.
            cur.execute("""
                SELECT id_deposit
                FROM deposit_ticket
                WHERE id_found = %s
                AND status_tiket = 'digunakan'
                AND waktu_serah IS NOT NULL
                FOR UPDATE
            """, (found['id_found'],))

            if not cur.fetchone():
                raise ValueError(
                    'Penyerahan barang belum diverifikasi.'
                )

            # Mencegah persetujuan klaim ganda.
            cur.execute("""
                SELECT id_claim
                FROM claim
                WHERE id_found = %s
                AND id_claim <> %s
                AND status_klaim IN (
                    'disetujui', 'selesai'
                )
                FOR UPDATE
            """, (found['id_found'], cid))

            if cur.fetchone():
                raise ValueError(
                    'Barang telah memiliki klaim yang disetujui.'
                )

            # Mencegah penerbitan tiket ganda.
            cur.execute("""
                SELECT id_handover
                FROM handover
                WHERE id_claim = %s
                FOR UPDATE
            """, (cid,))

            if cur.fetchone():
                raise ValueError(
                    'Tiket pengambilan sudah tersedia.'
                )

            # Menyimpan hasil verifikasi.
            cur.execute("""
                UPDATE claim
                SET status_klaim = 'disetujui',
                    hasil_verifikasi = 'lolos',
                    skor_verifikasi = NULL,
                    id_pemutus = %s,
                    waktu_keputusan = NOW(),
                    catatan_pengelola = %s
                WHERE id_claim = %s
            """, (
                petugas_id,
                catatan_lengkap,
                cid
            ))

            # Membuat tiket pengambilan.
            otp = f'{secrets.randbelow(1000000):06d}'
            token = secrets.token_urlsafe(32)
            nomor_tiket = f'LM-P-{cid:08d}'

            cur.execute("""
                INSERT INTO handover
                (
                    id_claim,
                    nomor_tiket,
                    kode_otp,
                    qr_token,
                    berlaku_hingga,
                    status_tiket
                )
                VALUES (
                    %s, %s, %s, %s,
                    DATE_ADD(NOW(), INTERVAL 72 HOUR),
                    'aktif'
                )
            """, (
                cid,
                nomor_tiket,
                otp,
                token
            ))

            # Memperbarui status barang.
            cur.execute("""
                UPDATE found_report
                SET status_laporan = 'dalam_klaim'
                WHERE id_found = %s
            """, (found['id_found'],))

            # Mencatat riwayat status.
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
                    'tersimpan',
                    'dalam_klaim',
                    %s,
                    %s
                )
            """, (
                found['id_found'],
                'Klaim lolos verifikasi kepemilikan.',
                petugas_id
            ))

            judul = 'Klaim disetujui'

            pesan = (
                f"Klaim barang {found['nama_barang']} "
                "telah lolos verifikasi kepemilikan. "
                "Buka menu Tiket untuk mengambil barang "
                "dalam waktu 72 jam."
            )

            tipe_notif = 'tiket'

        # ==========================================
        # KLAIM PERLU TINJAUAN
        # ==========================================

        elif decision == 'perlu_tinjauan':

            cur.execute("""
                UPDATE claim
                SET status_klaim = 'perlu_tinjauan',
                    hasil_verifikasi = 'perlu_tinjauan',
                    skor_verifikasi = NULL,
                    id_pemutus = %s,
                    waktu_keputusan = NOW(),
                    catatan_pengelola = %s
                WHERE id_claim = %s
            """, (
                petugas_id,
                catatan_lengkap,
                cid
            ))

            judul = 'Klaim dalam pemeriksaan lanjutan'

            pesan = (
                f"Pengajuan klaim barang "
                f"{found['nama_barang']} "
                "memerlukan pemeriksaan lanjutan "
                "oleh pengelola."
            )

            tipe_notif = 'hasil_klaim'

        # ==========================================
        # KLAIM DITOLAK
        # ==========================================

        else:

            cur.execute("""
                UPDATE claim
                SET status_klaim = 'ditolak',
                    hasil_verifikasi = 'tidak_lolos',
                    skor_verifikasi = NULL,
                    id_pemutus = %s,
                    waktu_keputusan = NOW(),
                    catatan_pengelola = %s
                WHERE id_claim = %s
            """, (
                petugas_id,
                catatan_lengkap,
                cid
            ))

            judul = 'Klaim ditolak'

            pesan = (
                f"Pengajuan klaim barang "
                f"{found['nama_barang']} "
                "belum memenuhi verifikasi kepemilikan. "
                "Hubungi pengelola apabila memerlukan "
                "penjelasan lebih lanjut."
            )

            tipe_notif = 'hasil_klaim'

        # ==========================================
        # NOTIFIKASI DAN AUDIT LOG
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
            tipe_notif,
            judul,
            pesan,
            'CLAIM',
            cid
        ))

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
            'putusan_klaim',
            'CLAIM',
            cid,
            f'Hasil verifikasi: {hasil_verifikasi}. '
            f'Keputusan: {decision}.'
        ))

        conn.commit()

        flash(
            'Hasil verifikasi dan keputusan berhasil disimpan.',
            'success'
        )

    except ValueError as e:

        conn.rollback()
        flash(str(e), 'warning')

    except Exception:

        conn.rollback()

        app.logger.exception(
            'Proses verifikasi kepemilikan gagal.'
        )

        flash(
            'Terjadi kesalahan saat menyimpan hasil verifikasi.',
            'danger'
        )

    finally:

        cur.close()

    return kembali()



# Halaman / proses: users
@app.route('/admin/pengguna')
@login_required('pengelola')
def users():
    q = request.args.get('q', '').strip()[:100]
    status = request.args.get('status', '')
    page = max(1, request.args.get('page', 1, type=int))
    where = ['1=1']; args = []
    if q:
        where.append('(nama_lengkap LIKE %s OR email LIKE %s OR program_studi LIKE %s)')
        args.extend(['%'+q+'%']*3)
    if status in ('aktif','nonaktif'):
        where.append('status_akun=%s'); args.append(status)
    clause = ' AND '.join(where)
    total = query('SELECT COUNT(*) n FROM app_user WHERE '+clause, tuple(args), True)['n']
    pages = max(1, (total+24)//25); page = min(page,pages)
    rows = query('SELECT id_user,nama_lengkap,email,program_studi,role,status_akun,email_terverifikasi,created_at,last_login FROM app_user WHERE '+clause+' ORDER BY created_at DESC,id_user DESC LIMIT 25 OFFSET %s', tuple(args+[25*(page-1)]))
    stats = query("SELECT COUNT(*) total, COALESCE(SUM(status_akun='aktif'),0) aktif, COALESCE(SUM(status_akun='nonaktif'),0) nonaktif, COALESCE(SUM(email_terverifikasi=1),0) verified FROM app_user", one=True)
    return render_template('pengelola/users.html', rows=rows, stats=stats, q=q, status=status, page=page, pages=pages)



# Halaman / proses: announcements_admin
@app.route('/admin/pengumuman', methods=['GET', 'POST'])
@login_required('pengelola')
def announcements_admin():
    if request.method == 'POST':
        aid = execute('INSERT INTO announcement(id_pembuat,judul,isi,tanggal_mulai,tanggal_selesai,status_tayang)\n        VALUES(%s,%s,%s,%s,%s,%s)', (session['uid'], request.form['judul'], request.form['isi'], request.form['tanggal_mulai'], request.form.get('tanggal_selesai') or None, request.form.get('status_tayang', 'draf')))
        audit('buat_pengumuman', 'ANNOUNCEMENT', aid, 'Pengumuman dibuat')
        flash('Pengumuman disimpan.', 'success')
    rows = query('SELECT * FROM announcement ORDER BY created_at DESC')
    return render_template('pengelola/announcements.html', rows=rows)


# Halaman / proses: audit_page
@app.route('/admin/audit')
@login_required('pengelola')
def audit_page():
    q = request.args.get('q','').strip()[:100]
    aksi = request.args.get('aksi','').strip()[:100]
    page = max(1, request.args.get('page',1,type=int))
    where = ['1=1']; args = []
    if q:
        where.append('(u.nama_lengkap LIKE %s OR a.keterangan LIKE %s OR a.entitas LIKE %s OR a.aksi LIKE %s)'); args.extend(['%'+q+'%']*4)
    if aksi:
        where.append('a.aksi=%s'); args.append(aksi)
    base = ' FROM audit_log a LEFT JOIN app_user u ON u.id_user=a.id_user WHERE '+' AND '.join(where)
    total = query('SELECT COUNT(*) n'+base,tuple(args),True)['n']
    pages = max(1,(total+24)//25); page=min(page,pages)
    rows = query('SELECT a.waktu_log,u.nama_lengkap,a.aksi,a.entitas,a.id_entitas,a.keterangan'+base+' ORDER BY a.waktu_log DESC,a.id_log DESC LIMIT 25 OFFSET %s',tuple(args+[25*(page-1)]))
    actions = query('SELECT DISTINCT aksi FROM audit_log ORDER BY aksi')
    return render_template('pengelola/audit.html',rows=rows,actions=actions,q=q,aksi=aksi,page=page,pages=pages,total=total)




# Halaman notifikasi pengelola.
@app.route('/admin/notifikasi')
@login_required('pengelola')
def admin_notifications():

    notifications = query("""
        SELECT
            id_notif,
            tipe_notif,
            judul,
            pesan,
            tipe_referensi,
            id_referensi,
            sudah_dibaca,
            created_at
        FROM notification
        WHERE id_user = %s
        ORDER BY sudah_dibaca ASC,
                 created_at DESC
    """, (session['uid'],))

    unread = query("""
        SELECT COUNT(*) AS total
        FROM notification
        WHERE id_user = %s
        AND sudah_dibaca = 0
    """, (session['uid'],), True)

    return render_template(
        'pengelola/notifications.html',
        notifications=notifications,
        unread_count=unread['total']
    )


# Menandai satu notifikasi telah dibaca.
@app.route(
    '/admin/notifikasi/<int:nid>/baca',
    methods=['POST']
)
@login_required('pengelola')
def admin_read_notification(nid):

    execute("""
        UPDATE notification
        SET sudah_dibaca = 1
        WHERE id_notif = %s
        AND id_user = %s
    """, (nid, session['uid']))

    return redirect(
        url_for('admin_notifications')
    )


# Menandai seluruh notifikasi telah dibaca.
@app.route(
    '/admin/notifikasi/baca-semua',
    methods=['POST']
)
@login_required('pengelola')
def admin_read_all_notifications():

    execute("""
        UPDATE notification
        SET sudah_dibaca = 1
        WHERE id_user = %s
        AND sudah_dibaca = 0
    """, (session['uid'],))

    flash(
        'Seluruh notifikasi telah ditandai dibaca.',
        'success'
    )

    return redirect(
        url_for('admin_notifications')
    )


# Menyediakan jumlah notifikasi pengelola
# untuk ditampilkan pada navbar.
@app.context_processor
def admin_notification_context():

    if not session.get('uid'):
        return {'admin_unread_count': 0}

    user = query("""
        SELECT role, status_akun
        FROM app_user
        WHERE id_user = %s
    """, (session['uid'],), True)

    if (
        not user
        or user['role'] != 'pengelola'
        or user['status_akun'] != 'aktif'
    ):
        return {'admin_unread_count': 0}

    result = query("""
        SELECT COUNT(*) AS total
        FROM notification
        WHERE id_user = %s
        AND sudah_dibaca = 0
    """, (session['uid'],), True)

    return {
        'admin_unread_count': result['total']
    }


# ==================================================
# DETAIL VERIFIKASI KLAIM
# ==================================================

@app.route('/admin/klaim/<int:cid>/detail')
@login_required('pengelola')
def admin_claim_detail(cid):

    # Data pengajuan klaim dan identitas pengaju.
    claim = query("""
        SELECT
            c.*,
            u.nama_lengkap AS nama_pengaju,
            u.email AS email_pengaju,
            u.program_studi AS prodi_pengaju
        FROM claim c
        JOIN app_user u
            ON u.id_user = c.id_user
        WHERE c.id_claim = %s
    """, (cid,), True)

    if not claim:
        abort(404)

    # Data laporan penemuan.
    found = query("""
        SELECT
            f.*,
            k.nama_kategori,
            u.nama_lengkap AS nama_pelapor,
            d.nomor_tiket,
            d.status_tiket AS status_deposit,
            d.waktu_serah
        FROM found_report f
        JOIN category k
            ON k.id_category = f.id_category
        JOIN app_user u
            ON u.id_user = f.id_user
        LEFT JOIN deposit_ticket d
            ON d.id_found = f.id_found
        WHERE f.id_found = %s
    """, (claim['id_found'],), True)

    if not found:
        abort(404)

    match = None
    lost = None
    match_source = None

    # Mengambil matching yang terhubung dengan klaim.
    if claim['id_match']:

        match = query("""
            SELECT m.*
            FROM match_result m
            JOIN lost_report l
                ON l.id_lost = m.id_lost
            WHERE m.id_match = %s
            AND m.id_found = %s
            AND l.id_user = %s
        """, (
            claim['id_match'],
            claim['id_found'],
            claim['id_user']
        ), True)

        if match:
            match_source = 'terhubung'

    # Data laporan kehilangan.
    if match:

        lost = query("""
            SELECT
                l.*,
                k.nama_kategori,
                u.nama_lengkap AS nama_pelapor
            FROM lost_report l
            JOIN category k
                ON k.id_category = l.id_category
            JOIN app_user u
                ON u.id_user = l.id_user
            WHERE l.id_lost = %s
            AND l.id_user = %s
        """, (
            match['id_lost'],
            claim['id_user']
        ), True)

    # Perbandingan atribut laporan.
    comparisons = []

    def normalize(value):
        return ' '.join(
            str(value or '').lower().split()
        )

    if lost:

        attributes = [
            ('Nama barang', 'nama_barang'),
            ('Kategori', 'nama_kategori'),
            ('Merek', 'merek'),
            ('Warna', 'warna'),
            ('Lokasi', 'lokasi_text')
        ]

        for label, field in attributes:

            found_value = found.get(field)
            lost_value = lost.get(field)

            if not normalize(found_value) or not normalize(lost_value):
                status = 'Data tidak lengkap'

            elif normalize(found_value) == normalize(lost_value):
                status = 'Sesuai'

            else:
                status = 'Perlu ditinjau'

            comparisons.append({
                'atribut': label,
                'temuan': found_value or '-',
                'kehilangan': lost_value or '-',
                'status': status
            })

        # Pemeriksaan kronologi.
        tanggal_hilang = lost.get('tanggal_hilang')
        tanggal_temuan = found.get('tanggal_temuan')

        if tanggal_hilang and tanggal_temuan:

            status_tanggal = (
                'Sesuai'
                if tanggal_temuan >= tanggal_hilang
                else 'Perlu ditinjau'
            )

        else:
            status_tanggal = 'Data tidak lengkap'

        comparisons.append({
            'atribut': 'Kronologi tanggal',
            'temuan': tanggal_temuan or '-',
            'kehilangan': tanggal_hilang or '-',
            'status': status_tanggal
        })

    # Memeriksa penerimaan fisik barang.
    physical_received = (
        found['tanggal_diterima'] is not None
        and found['status_deposit'] == 'digunakan'
        and found['waktu_serah'] is not None
    )

    # Memeriksa kelayakan persetujuan klaim.
    can_approve = (
        physical_received
        and found['status_laporan'] == 'tersimpan'
        and found['deleted_at'] is None
        and claim['id_user'] != found['id_user']
        and (claim['id_match'] is None or (match and lost and lost['deleted_at'] is None and lost['status_laporan'] in ('aktif','berpotensi_cocok') and match['status_match']=='disarankan'))
        and claim['status_klaim'] in (
            'diajukan',
            'perlu_tinjauan'
        )
    )

    return render_template(
        'pengelola/claim_detail.html',
        claim=claim,
        found=found,
        lost=lost,
        match=match,
        match_source=match_source,
        comparisons=comparisons,
        physical_received=physical_received,
        can_approve=can_approve
    )



# ==================================================
# AKSES BUKTI KEPEMILIKAN KLAIM
# ==================================================

@app.route('/admin/klaim/<int:cid>/bukti')
@login_required('pengelola')
def admin_claim_evidence(cid):

    claim = query("""
        SELECT
            id_claim,
            bukti_alternatif
        FROM claim
        WHERE id_claim = %s
    """, (cid,), True)

    # Memastikan klaim dan bukti tersedia.
    if not claim or not claim['bukti_alternatif']:
        abort(404)

    # Menentukan direktori penyimpanan bukti.
    folder = (
        Path(app.config['CLAIM_EVIDENCE_FOLDER'])
    ).resolve()

    relative_path = Path(
        claim['bukti_alternatif']
    )

    # Memastikan format lokasi file sesuai.
    if (
        len(relative_path.parts) != 2
        or relative_path.parts[0] != 'claim_evidence'
    ):
        abort(403)

    filename = relative_path.name

    file_path = (
        folder / filename
    ).resolve()

    # Mencegah akses file di luar direktori bukti.
    if file_path.parent != folder:
        abort(403)

    if not file_path.is_file():
        abort(404)

    # Memeriksa format file.
    allowed_extensions = {
        '.jpg',
        '.jpeg',
        '.png',
        '.webp',
        '.pdf',
        '.doc',
        '.docx'
    }

    extension = file_path.suffix.lower()

    if extension not in allowed_extensions:
        abort(403)

    # Dokumen Word diunduh, foto dan PDF dapat dibuka.
    download_file = extension in {
        '.doc',
        '.docx'
    }

    response = send_from_directory(
        str(folder),
        filename,
        as_attachment=download_file
    )

    # Mencegah penyimpanan bukti dalam cache browser.
    response.headers['Cache-Control'] = (
        'no-store, private'
    )

    response.headers['X-Content-Type-Options'] = (
        'nosniff'
    )

    # Mencatat aktivitas pengelola.
    audit(
        'akses_bukti_klaim',
        'CLAIM',
        cid,
        'Pengelola mengakses bukti kepemilikan.'
    )

    return response



# ==================================================
# PENGEMBALIAN BARANG KEPADA PEMILIK
# ==================================================

@app.route('/admin/pengembalian')
@login_required('pengelola')
def admin_handovers():

    handovers = query("""
        SELECT
            h.id_handover,
            h.nomor_tiket,
            h.berlaku_hingga,
            h.jumlah_salah,
            h.waktu_serah,

            CASE
                WHEN h.status_tiket = 'aktif'
                     AND h.berlaku_hingga <= NOW()
                THEN 'kedaluwarsa'

                ELSE h.status_tiket
            END AS status_tiket,

            c.id_claim,
            c.status_klaim,
            c.hasil_verifikasi,

            f.id_found,
            f.nama_barang,
            f.merek,
            f.warna,
            f.foto,
            f.lokasi_simpan,
            f.status_laporan,

            u.nama_lengkap AS nama_pemilik,
            u.email AS email_pemilik,
            u.program_studi AS prodi_pemilik,

            s.nama_tempat,
            s.deskripsi_lokasi,
            s.hari_operasi,
            s.jam_buka,
            s.jam_tutup

        FROM handover h

        JOIN claim c
            ON c.id_claim = h.id_claim

        JOIN found_report f
            ON f.id_found = c.id_found

        JOIN app_user u
            ON u.id_user = c.id_user

        JOIN service_point s
            ON s.id_service_point = f.id_service_point

        WHERE f.deleted_at IS NULL

        ORDER BY
            CASE
                WHEN h.status_tiket = 'aktif'
                     AND h.berlaku_hingga > NOW()
                THEN 0

                ELSE 1
            END,
            h.created_at DESC
    """)

    stats = {
        'aktif': 0,
        'digunakan': 0,
        'kedaluwarsa': 0,
        'terkunci': 0,
        'dibatalkan': 0
    }

    for h in handovers:

        status = h['status_tiket']

        if status in stats:
            stats[status] += 1

    return render_template(
        'pengelola/handovers.html',
        handovers=handovers,
        stats=stats
    )


# ==================================================
# PROSES VERIFIKASI TIKET PENGAMBILAN
# ==================================================

@app.route(
    '/admin/pengembalian/verifikasi',
    methods=['POST']
)
@login_required('pengelola')
def admin_verify_handover():

    nomor_tiket = request.form.get(
        'nomor_tiket', ''
    ).strip()

    kode = request.form.get(
        'kode', ''
    ).strip()

    metode = request.form.get(
        'metode', 'otp'
    ).strip()

    catatan_serah = request.form.get(
        'catatan_serah', ''
    ).strip()

    konfirmasi_fisik = (
        request.form.get('konfirmasi_fisik') == '1'
    )

    berhasil, pesan = verify_handover_ticket(
        nomor_tiket=nomor_tiket,
        kode=kode,
        petugas_id=session['uid'],
        metode=metode,
        konfirmasi_fisik=konfirmasi_fisik,
        catatan_serah=catatan_serah
    )

    flash(
        pesan,
        'success' if berhasil else 'danger'
    )

    return redirect(
        url_for('admin_handovers')
    )
