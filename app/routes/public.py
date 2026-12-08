# Modul halaman public — setiap fungsi menangani satu endpoint.
from app.core import app, mysql, bcrypt, os, re, secrets, string, datetime, date, timedelta, render_template, request, redirect, url_for, session, flash, abort, traceback
from app.services.common import query, execute, audit, notify, login_required, form_data, save_uploaded_photo, save_claim_evidence

@app.route('/')
def index():
    stats = {
        'kehilangan': query("""SELECT COUNT(*) AS n FROM lost_report
            WHERE status_laporan IN ('aktif', 'berpotensi_cocok')
            AND deleted_at IS NULL""", one=True)['n'],
        'temuan': query("""SELECT COUNT(*) AS n FROM found_report
            WHERE status_laporan IN ('tersimpan', 'dalam_klaim', 'menunggu_penyerahan')
            AND deleted_at IS NULL""", one=True)['n'],
        'dikembalikan': query("""SELECT COUNT(*) AS n FROM found_report
            WHERE status_laporan = 'dikembalikan' AND deleted_at IS NULL""", one=True)['n']
    }
    latest_lost = query("""
        SELECT l.id_lost AS id, l.nama_barang, l.merek, l.warna,
               l.foto, l.lokasi_text, l.tanggal_hilang, l.created_at, l.status_laporan
        FROM lost_report l
        WHERE l.status_laporan IN ('aktif', 'berpotensi_cocok', 'dikembalikan')
          AND l.deleted_at IS NULL
        ORDER BY l.created_at DESC LIMIT 6
    """)
    latest_found = query("""
        SELECT f.id_found AS id, f.nama_barang, f.merek, f.warna, f.foto,
               COALESCE(f.lokasi_text, l.nama_lokasi) AS nama_lokasi,
               f.tanggal_temuan, f.created_at, f.status_laporan
        FROM found_report f
        LEFT JOIN campus_location l ON f.id_location = l.id_location
        WHERE f.status_laporan IN ('tersimpan', 'dalam_klaim', 'menunggu_penyerahan', 'dikembalikan')
          AND f.deleted_at IS NULL
        ORDER BY f.created_at DESC LIMIT 6
    """)
    announcements = query("""
        SELECT judul, isi FROM announcement
        WHERE status_tayang = 'tayang' AND tanggal_mulai <= CURDATE()
          AND (tanggal_selesai IS NULL OR tanggal_selesai >= CURDATE())
        ORDER BY created_at DESC LIMIT 3
    """)
    return render_template('public/index.html', stats=stats, latest_lost=latest_lost, latest_found=latest_found, announcements=announcements)

@app.route('/cari')
def search():
    term = request.args.get('q', '').strip()
    category = request.args.get('kategori', '')
    sql = """
        SELECT f.id_found AS id, f.nama_barang, f.warna, f.merek,
               f.deskripsi, f.foto, f.tanggal_temuan, f.status_laporan,
               c.nama_kategori, COALESCE(f.lokasi_text, l.nama_lokasi) AS nama_lokasi
        FROM found_report f
        JOIN category c ON c.id_category = f.id_category
        LEFT JOIN campus_location l ON l.id_location = f.id_location
        WHERE f.status_laporan IN ('tersimpan', 'dalam_klaim', 'menunggu_penyerahan')
          AND f.deleted_at IS NULL
    """
    args = []
    if term:
        sql += """ AND (f.nama_barang LIKE %s OR f.deskripsi LIKE %s
                    OR f.merek LIKE %s OR f.warna LIKE %s OR f.lokasi_text LIKE %s)"""
        args += [f'%{term}%'] * 5
    if category:
        sql += ' AND f.id_category=%s'
        args.append(category)
    sql += ' ORDER BY f.created_at DESC'
    items = query(sql, tuple(args))
    cats = query("""SELECT * FROM category WHERE status_aktif=1 ORDER BY nama_kategori""")
    return render_template('public/search.html', items=items, categories=cats, q=term, selected=category)

@app.route('/barang/<int:item_id>')
def item_detail(item_id):
    item = query("""
        SELECT f.id_found, f.id_user, f.nama_barang, f.merek, f.warna,
               f.deskripsi, f.foto, f.tanggal_temuan, f.status_laporan,
               c.nama_kategori, COALESCE(f.lokasi_text, l.nama_lokasi) AS nama_lokasi,
               s.nama_tempat, s.deskripsi_lokasi, s.hari_operasi, s.jam_buka, s.jam_tutup
        FROM found_report f
        JOIN category c ON c.id_category = f.id_category
        LEFT JOIN campus_location l ON l.id_location = f.id_location
        JOIN service_point s ON s.id_service_point = f.id_service_point
        WHERE f.id_found = %s
          AND f.status_laporan IN ('tersimpan', 'dalam_klaim', 'menunggu_penyerahan', 'dikembalikan')
          AND f.deleted_at IS NULL
    """, (item_id,), True)
    if not item:
        abort(404)
    return render_template('public/found_detail.html', item=item)

@app.route('/barang-hilang/<int:item_id>')
def lost_detail(item_id):
    item = query("""
        SELECT l.id_lost, l.nama_barang, l.merek, l.warna, l.deskripsi,
               l.foto, l.tanggal_hilang, l.lokasi_text, c.nama_kategori, l.status_laporan
        FROM lost_report l
        JOIN category c ON c.id_category = l.id_category
        WHERE l.id_lost = %s
          AND l.status_laporan IN ('aktif', 'berpotensi_cocok', 'dikembalikan')
          AND l.deleted_at IS NULL
    """, (item_id,), True)
    if not item:
        abort(404)
    return render_template('public/lost_detail.html', item=item)

@app.route('/panduan')
def guide():
    return render_template('public/guide.html')
