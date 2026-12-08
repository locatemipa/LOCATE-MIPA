# Modul halaman errors — setiap fungsi menangani satu endpoint.
from app.core import app, mysql, bcrypt, os, re, secrets, string, datetime, date, timedelta, render_template, request, redirect, url_for, session, flash, abort, traceback
from app.services.common import query, execute, audit, notify, login_required, form_data, save_uploaded_photo, save_claim_evidence

# Halaman / proses: forbidden
@app.errorhandler(403)
def forbidden(e):
    return (render_template('errors/message.html', title='Akses ditolak', message='Kamu tidak memiliki izin membuka halaman ini.'), 403)


# Halaman / proses: not_found
@app.errorhandler(404)
def not_found(e):
    return (render_template('errors/message.html', title='Halaman tidak ditemukan', message='Data mungkin tidak tersedia atau sudah tidak ditampilkan.'), 404)
