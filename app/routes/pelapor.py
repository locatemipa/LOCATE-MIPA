
# Modul halaman pelapor LOCATE MIPA.
from app.services.deposit_service import regenerate_deposit_ticket
from app.services.qr_service import generate_qr_image
from app.core import (
    app, mysql, bcrypt, os, re, secrets,
    string, datetime, date, timedelta,
    render_template, request, redirect,
    url_for, session, flash, abort, traceback
)

from app.services.common import (
    query,
    execute,
    audit,
    notify,
    login_required,
    form_data,
    save_uploaded_photo,
    save_claim_evidence
)

from app.services.deposit_service import create_deposit_ticket
from app.services.email_service import send_email

from app.services.matching_service import (
    match_lost_report,
    match_found_report
)


# ==================================================
# 1. DASHBOARD PELAPOR
# ==================================================

@app.route('/dashboard')
@login_required('pelapor')
def dashboard():

    uid = session['uid']

    # Daftar laporan kehilangan pengguna.
    lost_reports = query(
        """
        SELECT l.*, c.nama_kategori
        FROM lost_report l
        JOIN category c
            ON c.id_category = l.id_category
        WHERE l.id_user = %s
        AND l.deleted_at IS NULL
        AND l.status_laporan NOT IN (
            'dibatalkan', 'diarsipkan'
        )
        ORDER BY l.created_at DESC
        """,
        (uid,)
    )

    # Daftar laporan penemuan pengguna.
    found_reports = query(
        """
        SELECT f.*, c.nama_kategori,
               s.nama_tempat,
               s.deskripsi_lokasi,
               s.hari_operasi,
               s.jam_buka,
               s.jam_tutup, d.nomor_tiket AS nomor_tiket_deposit,
               d.berlaku_hingga AS deposit_berlaku_hingga,
               d.status_tiket AS deposit_status
        FROM found_report f
        JOIN category c
            ON c.id_category = f.id_category
        JOIN service_point s
            ON s.id_service_point = f.id_service_point
        LEFT JOIN deposit_ticket d ON d.id_found = f.id_found
        WHERE f.id_user = %s
        AND f.deleted_at IS NULL
        ORDER BY f.created_at DESC
        """,
        (uid,)
    )

    # Hasil pencocokan otomatis.
    matches = query(
        """
        SELECT
            m.id_match,
            m.id_lost,
            m.id_found,
            m.skor_kecocokan,
            m.label_kecocokan,
            m.status_match,
            l.id_user AS id_pemilik,
            f.id_user AS id_penemu,
            l.nama_barang AS nama_hilang,
            f.nama_barang AS nama_temuan,
            f.foto,
            f.warna,
            f.merek,
            f.lokasi_text,
            f.tanggal_temuan,
            f.status_laporan AS status_temuan
        FROM match_result m
        JOIN lost_report l
            ON l.id_lost = m.id_lost
        JOIN found_report f
            ON f.id_found = m.id_found
        WHERE (
            l.id_user = %s
            OR f.id_user = %s
        )
        AND l.id_user <> f.id_user
        AND l.deleted_at IS NULL
        AND f.deleted_at IS NULL
        AND l.status_laporan = 'aktif'
        AND f.status_laporan IN (
            'menunggu_penyerahan',
            'tersimpan'
        )
        AND m.status_match = 'disarankan'
        ORDER BY m.skor_kecocokan DESC
        """,
        (uid, uid)
    )

    # Ringkasan jumlah laporan.
    counts = {
        'kehilangan': len(lost_reports),
        'temuan': len(found_reports),
        'kecocokan': len(matches),
        'klaim': query(
            """
            SELECT COUNT(*) AS n
            FROM claim
            WHERE id_user = %s
            """,
            (uid,),
            True
        )['n']
    }

    # Notifikasi terbaru.
    notifications = query(
        """
        SELECT *
        FROM notification
        WHERE id_user = %s
        ORDER BY created_at DESC
        LIMIT 5
        """,
        (uid,)
    )

    # Lokasi penyimpanan resmi.
    service_point = query(
        """
        SELECT *
        FROM service_point
        WHERE id_service_point = 1
        """,
        one=True
    )

    return render_template(
        'pelapor/dashboard.html',
        counts=counts,
        notifications=notifications,
        lost_reports=lost_reports,
        found_reports=found_reports,
        matches=matches,
        service_point=service_point
    )


# ==================================================
# 2. PEMBUATAN LAPORAN PENEMUAN
# ==================================================

@app.route('/lapor/temuan', methods=['GET', 'POST'])
@login_required('pelapor')
def found_create():

    cats, locs = form_data()

    svc = query(
        """
        SELECT *
        FROM service_point
        WHERE id_service_point = 1
        """,
        one=True
    )

    if request.method == 'POST':

        lokasi = request.form.get(
            'lokasi_text', ''
        ).strip()

        ciri = request.form.get(
            'ciri_privat', ''
        ).strip()

        if len(ciri) < 10:

            flash(
                'Ciri privat minimal 10 karakter.',
                'danger'
            )

        elif not lokasi:

            flash(
                'Lokasi barang harus diisi.',
                'danger'
            )

        elif not svc:

            flash(
                'Tempat pengelolaan barang belum tersedia.',
                'danger'
            )

        else:

            try:

                foto = save_uploaded_photo(
                    request.files.get('foto'),
                    required=True
                )

                # Menyimpan laporan penemuan.
                fid = execute(
                    """
                    INSERT INTO found_report
                    (
                        id_user,
                        id_category,
                        id_location,
                        id_service_point,
                        nama_barang,
                        merek,
                        warna,
                        deskripsi,
                        foto,
                        tanggal_temuan,
                        ciri_privat,
                        nama_penemu,
                        lokasi_text,
                        status_laporan
                    )
                    VALUES (
                        %s,%s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,
                        'menunggu_penyerahan'
                    )
                    """,
                    (
                        session['uid'],
                        request.form['id_category'],
                        None,
                        svc['id_service_point'],
                        request.form['nama_barang'],
                        request.form.get('merek') or None,
                        request.form['warna'],
                        request.form['deskripsi'],
                        foto,
                        request.form['tanggal_temuan'],
                        ciri,
                        request.form.get('nama_penemu') or None,
                        lokasi
                    )
                )

                # Mencatat status awal laporan.
                execute(
                    """
                    INSERT INTO status_history
                    (
                        id_found,
                        status_baru,
                        id_pengubah,
                        alasan
                    )
                    VALUES (
                        %s,
                        'menunggu_penyerahan',
                        %s,
                        'Laporan penemuan dibuat'
                    )
                    """,
                    (
                        fid,
                        session['uid']
                    )
                )

                audit(
                    'buat_laporan',
                    'FOUND_REPORT',
                    fid,
                    'Laporan penemuan dibuat'
                )

                flash(
                    'Laporan penemuan berhasil disimpan.',
                    'success'
                )

                # Terbitkan tiket dan kirim kode asli melalui email.
                try:
                    ticket = create_deposit_ticket(fid, session['uid'])
                    if ticket:
                        user = query(
                            'SELECT email FROM app_user WHERE id_user=%s',
                            (session['uid'],), True
                        )
                        body = (
                            f"Nomor tiket: {ticket['nomor_tiket']}\n"
                            f"OTP: {ticket['kode_otp']}\n"
                            f"Token QR: {ticket['qr_token']}\n"
                            "Berlaku selama 7 hari.\n"
                            f"Serahkan barang ke {svc['nama_tempat']}, {svc['deskripsi_lokasi']}.\n"
                            f"Jadwal: {svc['hari_operasi']}, {svc['jam_buka']} - {svc['jam_tutup']}.\n"
                            "Tunjukkan kode hanya kepada pengelola saat penyerahan."
                        )
                        if user and send_email(user['email'], 'Tiket penyerahan LOCATE MIPA', body):
                            flash('Tiket penyerahan dikirim melalui email.', 'success')
                        else:
                            flash('Tiket dibuat, tetapi email gagal dikirim. Hubungi pengelola.', 'warning')
                except Exception:
                    mysql.connection.rollback()
                    app.logger.exception('Penerbitan atau pengiriman tiket gagal')
                    flash('Laporan tersimpan, tetapi penerbitan atau pengiriman tiket gagal. Hubungi pengelola.', 'warning')

                # Pencocokan otomatis.
                try:

                    jumlah_match = match_found_report(fid)

                    if jumlah_match > 0:

                        flash(
                            f'Ditemukan {jumlah_match} '
                            'laporan kehilangan yang serupa.',
                            'success'
                        )

                except Exception:

                    mysql.connection.rollback()

                    app.logger.exception(
                        'Pencocokan laporan penemuan gagal'
                    )

                    flash(
                        'Laporan tersimpan, tetapi '
                        'pencocokan otomatis gagal.',
                        'warning'
                    )

                return redirect(
                    url_for('dashboard')
                )

            except ValueError as e:

                flash(str(e), 'danger')

    return render_template(
        'pelapor/report_found.html',
        kind='temuan',
        categories=cats,
        locations=locs,
        service_point=svc
    )


# ==================================================
# 3. PEMBUATAN LAPORAN KEHILANGAN
# ==================================================

@app.route('/lapor/kehilangan', methods=['GET', 'POST'])
@login_required('pelapor')
def lost_create():

    cats, locs = form_data()

    if request.method == 'POST':

        lokasi = request.form.get(
            'lokasi_text', ''
        ).strip()

        ciri = request.form.get(
            'ciri_khusus', ''
        ).strip()

        if not lokasi:

            flash(
                'Lokasi barang harus diisi.',
                'danger'
            )

        elif len(ciri) < 10:

            flash(
                'Ciri khusus minimal 10 karakter.',
                'danger'
            )

        else:

            try:

                foto = save_uploaded_photo(
                    request.files.get('foto'),
                    required=False
                )

                # Menyimpan laporan kehilangan.
                lid = execute(
                    """
                    INSERT INTO lost_report
                    (
                        id_user,
                        id_category,
                        id_location,
                        nama_barang,
                        merek,
                        warna,
                        deskripsi,
                        foto,
                        tanggal_hilang,
                        ciri_khusus,
                        lokasi_text,
                        status_laporan
                    )
                    VALUES (
                        %s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,
                        'aktif'
                    )
                    """,
                    (
                        session['uid'],
                        request.form['id_category'],
                        None,
                        request.form['nama_barang'],
                        request.form.get('merek') or None,
                        request.form['warna'],
                        request.form['deskripsi'],
                        foto,
                        request.form['tanggal_hilang'],
                        ciri,
                        lokasi
                    )
                )

                # Mencatat status awal kehilangan.
                execute(
                    """
                    INSERT INTO status_history
                    (
                        id_lost,
                        status_baru,
                        id_pengubah,
                        alasan
                    )
                    VALUES (
                        %s,
                        'aktif',
                        %s,
                        'Barang belum ditemukan'
                    )
                    """,
                    (
                        lid,
                        session['uid']
                    )
                )

                audit(
                    'buat_laporan',
                    'LOST_REPORT',
                    lid,
                    'Laporan kehilangan dibuat'
                )

                flash(
                    'Laporan kehilangan berhasil disimpan.',
                    'success'
                )

                # Pencocokan otomatis.
                try:

                    jumlah_match = match_lost_report(lid)

                    if jumlah_match > 0:

                        flash(
                            f'Ditemukan {jumlah_match} '
                            'laporan penemuan yang serupa.',
                            'success'
                        )

                except Exception:

                    mysql.connection.rollback()

                    app.logger.exception(
                        'Pencocokan laporan kehilangan gagal'
                    )

                    flash(
                        'Laporan tersimpan, tetapi '
                        'pencocokan otomatis gagal.',
                        'warning'
                    )

                return redirect(
                    url_for('dashboard')
                )

            except ValueError as e:

                flash(str(e), 'danger')

    return render_template(
        'pelapor/report_lost.html',
        kind='kehilangan',
        categories=cats,
        locations=locs
    )


# ==================================================
# 4. PENGAJUAN KLAIM BARANG
# ==================================================

# Halaman / proses: claim
@app.route('/klaim/<int:found_id>', methods=['GET', 'POST'])
@login_required('pelapor')
def claim(found_id):

    f = query(
        """
        SELECT *
        FROM found_report
        WHERE id_found=%s
        AND deleted_at IS NULL
        """,
        (found_id,),
        True
    )

    if not f:
        abort(404)

    # Mencegah penemu mengklaim barang sendiri.
    if f['id_user'] == session['uid']:

        flash(
            'Kamu tidak dapat mengklaim barang temuanmu sendiri.',
            'danger'
        )

        return redirect(
            url_for('item_detail', item_id=found_id)
        )

    # Klaim hanya tersedia setelah barang diterima pengelola.
    if f['status_laporan'] != 'tersimpan':

        flash(
            'Barang belum tersedia untuk diklaim.',
            'warning'
        )

        return redirect(
            url_for('item_detail', item_id=found_id)
        )

    # Jangan mengirim ciri rahasia ke template klaim.
    public_item = dict(f)
    public_item.pop('ciri_privat', None)

    match_options = query("""
        SELECT m.id_match, m.skor_kecocokan, l.id_lost,
               l.nama_barang, l.merek, l.warna, l.tanggal_hilang
        FROM match_result m
        JOIN lost_report l ON l.id_lost = m.id_lost
        WHERE m.id_found = %s AND l.id_user = %s
          AND l.deleted_at IS NULL
          AND l.status_laporan IN ('aktif', 'berpotensi_cocok')
          AND m.status_match = 'disarankan'
        ORDER BY m.skor_kecocokan DESC, m.id_match DESC
    """, (found_id, session['uid']))

    selected_match = request.form.get('id_match', '')

    def claim_form():
        return render_template(
            'pelapor/claim.html', item=public_item,
            match_options=match_options, selected_match=selected_match,
            jawaban=request.form.get('jawaban_ciri', '')
        )

    if request.method == 'POST':
        if selected_match != 'none' and selected_match not in {
            str(m['id_match']) for m in match_options
        }:
            flash('Pilih laporan kehilangan yang valid atau pilih tanpa laporan terkait.', 'danger')
            return claim_form()


        jawaban = request.form.get(
            'jawaban_ciri', ''
        ).strip()

        if len(jawaban) < 10:

            flash(
                'Jawaban ciri minimal 10 karakter.',
                'danger'
            )

        else:

            n = query(
                """
                SELECT COUNT(*) AS n
                FROM claim
                WHERE id_found = %s
                AND id_user = %s
                AND status_klaim NOT IN (
                    'ditolak',
                    'dibatalkan',
                    'kedaluwarsa'
                )
                """,
                (
                    found_id,
                    session['uid']
                ),
                True
            )['n']

            if n >= 1:

                flash(
                    'Kamu sudah memiliki klaim aktif untuk barang ini.',
                    'danger'
                )

            else:

                try:

                    bukti_path = save_claim_evidence(
                        request.files.get(
                            'bukti_alternatif'
                        )
                    )

                except ValueError as e:

                    flash(str(e), 'danger')

                    return claim_form()

                # Validasi ulang dalam transaksi untuk mencegah klaim ganda.
                conn = mysql.connection
                cur = conn.cursor()
                try:
                    cur.execute("""
                        SELECT id_found FROM found_report
                        WHERE id_found=%s AND id_user<>%s
                          AND deleted_at IS NULL AND status_laporan='tersimpan'
                        FOR UPDATE
                    """, (found_id, session['uid']))
                    if not cur.fetchone():
                        conn.rollback()
                        flash('Barang tidak tersedia untuk diklaim.', 'warning')
                        return redirect(url_for('item_detail', item_id=found_id))
                    cur.execute("""
                        SELECT id_claim FROM claim
                        WHERE id_found=%s AND id_user=%s
                          AND status_klaim NOT IN ('ditolak','dibatalkan','kedaluwarsa')
                        FOR UPDATE
                    """, (found_id, session['uid']))
                    if cur.fetchone():
                        conn.rollback()
                        flash('Kamu sudah memiliki klaim aktif.', 'warning')
                        return redirect(url_for('dashboard'))
                    
                    # Validasi pilihan pengguna di dalam transaksi.
                    id_match = None
                    if selected_match != 'none':
                        cur.execute("""
                            SELECT m.id_match
                            FROM match_result m
                            JOIN lost_report l ON l.id_lost = m.id_lost
                            WHERE m.id_match = %s AND m.id_found = %s
                              AND l.id_user = %s AND l.deleted_at IS NULL
                              AND l.status_laporan IN ('aktif', 'berpotensi_cocok')
                              AND m.status_match = 'disarankan'
                            FOR UPDATE
                        """, (int(selected_match), found_id, session['uid']))
                        match = cur.fetchone()
                        if not match:
                            conn.rollback()
                            flash('Laporan terkait tidak lagi tersedia. Pilih kembali.', 'warning')
                            return redirect(url_for('claim', found_id=found_id))
                        id_match = match['id_match']

                    # Menyimpan pengajuan klaim.
                    cur.execute("""
                        INSERT INTO claim
                        (
                            id_found,
                            id_user,
                            id_match,
                            jawaban_ciri,
                            bukti_alternatif
                        )
                        VALUES (%s,%s,%s,%s,%s)
                    """, (
                        found_id,
                        session['uid'],
                        id_match,
                        jawaban,
                        bukti_path
                    ))

                    cid = cur.lastrowid

                    # Notifikasi kepada pengelola aktif.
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
                            id_user,
                            'sistem',
                            'Pengajuan klaim baru',
                            %s,
                            'CLAIM',
                            %s
                        FROM app_user
                        WHERE role = 'pengelola'
                        AND status_akun = 'aktif'
                    """, (
                        f"Ada pengajuan klaim baru untuk "
                        f"barang {f['nama_barang']}. "
                        "Silakan periksa bukti kepemilikan.",
                        cid
                    ))

                    conn.commit()

                except Exception:
                    conn.rollback()
                    app.logger.exception('Pengajuan klaim gagal')
                    flash('Klaim gagal disimpan. Silakan coba kembali.', 'danger')
                    return claim_form()
                finally:
                    cur.close()

                # Notifikasi kepada penemu.
                notify(
                    f['id_user'],
                    'Klaim baru',
                    'Ada klaim baru pada barang temuanmu.',
                    'hasil_klaim',
                    'CLAIM',
                    cid
                )

                audit(
                    'ajukan_klaim',
                    'CLAIM',
                    cid,
                    'Klaim diajukan'
                )

                flash(
                    'Klaim berhasil diajukan untuk ditinjau.',
                    'success'
                )

                return redirect(
                    url_for('dashboard')
                )

    return claim_form()



# ==================================================
# 5. TIKET SERAH TERIMA
# ==================================================

@app.route('/tiket')
@login_required('pelapor')
def tickets():

    uid = session['uid']

    # Daftar tiket pengambilan barang.
    rows = query(
        """
        SELECT
            h.*,
            c.id_user,
            c.status_klaim,
            f.nama_barang,
            f.status_laporan,
            s.nama_tempat,
            s.deskripsi_lokasi,
            s.hari_operasi,
            s.jam_buka,
            s.jam_tutup,

            CASE
                WHEN h.status_tiket = 'aktif'
                     AND h.berlaku_hingga <= NOW()
                THEN 'kedaluwarsa'

                WHEN h.status_tiket = 'aktif'
                     AND (
                         c.status_klaim <> 'disetujui'
                         OR f.status_laporan <> 'dalam_klaim'
                         OR f.deleted_at IS NOT NULL
                     )
                THEN 'dibatalkan'

                ELSE h.status_tiket
            END AS status_efektif

        FROM handover h

        JOIN claim c
            ON c.id_claim = h.id_claim

        JOIN found_report f
            ON f.id_found = c.id_found

        JOIN service_point s
            ON s.id_service_point = f.id_service_point

        WHERE c.id_user = %s

        ORDER BY h.created_at DESC
        """,
        (uid,)
    )

    # Menghasilkan QR Code untuk tiket pengambilan aktif.
    for ticket in rows:

        ticket['qr_image'] = None

        if (
            ticket['status_efektif'] == 'aktif'
            and ticket['qr_token']
        ):

            try:

                ticket['qr_image'] = generate_qr_image(
                    ticket['qr_token']
                )

            except Exception:

                app.logger.exception(
                    'Pembuatan QR pengambilan gagal.'
                )

        # Jangan mengirim token mentah ke template.
        ticket.pop('qr_token', None)

        # Jangan tampilkan OTP tiket yang tidak aktif.
        if ticket['status_efektif'] != 'aktif':

            ticket['kode_otp'] = None

    # Daftar tiket penyerahan barang.
    deposit_tickets = query(
        """
        SELECT
            d.id_deposit,
            d.nomor_tiket,
            d.berlaku_hingga,

            CASE
                WHEN d.status_tiket = 'aktif'
                     AND d.berlaku_hingga <= NOW()
                THEN 'kedaluwarsa'

                ELSE d.status_tiket
            END AS status_tiket,

            f.nama_barang,
            f.status_laporan,
            s.nama_tempat,
            s.deskripsi_lokasi,
            s.hari_operasi,
            s.jam_buka,
            s.jam_tutup

        FROM deposit_ticket d

        JOIN found_report f
            ON f.id_found = d.id_found

        JOIN service_point s
            ON s.id_service_point = f.id_service_point

        WHERE f.id_user = %s
        AND f.deleted_at IS NULL

        ORDER BY d.created_at DESC
        """,
        (uid,)
    )

    response = app.make_response(
        render_template(
            'pelapor/tickets.html',
            tickets=rows,
            deposit_tickets=deposit_tickets
        )
    )

    # Mencegah penyimpanan kode verifikasi dalam cache.
    response.headers['Cache-Control'] = 'no-store, private'

    return response





# ==================================================
# 6. NOTIFIKASI PENGGUNA
# ==================================================

@app.route('/notifikasi')
@login_required()
def notifications():

    uid = session['uid']

    rows = query(
        """
        SELECT *
        FROM notification
        WHERE id_user=%s
        ORDER BY created_at DESC
        """,
        (uid,)
    )

    return render_template(
        'pelapor/notifications.html',
        notifications=rows,
        rows=rows
    )


@app.route('/notifikasi/baca-semua', methods=['POST'])
@login_required()
def read_all_notifications():

    uid = session['uid']

    execute(
        """
        UPDATE notification
        SET sudah_dibaca=1
        WHERE id_user=%s
        AND sudah_dibaca=0
        """,
        (uid,)
    )

    return redirect(url_for('notifications'))


# Penerbitan ulang OTP dan QR penyerahan.
@app.route('/tiket/penyerahan/<int:deposit_id>/kode', methods=['POST'])
@login_required('pelapor')
def regenerate_deposit_code(deposit_id):

    try:
        ticket = regenerate_deposit_ticket(
            deposit_id,
            session['uid']
        )

        ticket['qr_image'] = generate_qr_image(
            ticket['qr_token']
        )

        response = app.make_response(
            render_template(
                'pelapor/deposit_code.html',
                ticket=ticket
            )
        )

        response.headers['Cache-Control'] = 'no-store'

        return response

    except ValueError as e:
        flash(str(e), 'warning')

    except Exception:
        app.logger.exception(
            'Penerbitan ulang kode penyerahan gagal'
        )

        flash(
            'Kode gagal diterbitkan. Silakan coba kembali.',
            'danger'
        )

    return redirect(url_for('tickets'))