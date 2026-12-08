# Modul autentikasi LOCATE MIPA.

from app.core import (
    app, mysql, bcrypt, os, re, secrets, string,
    datetime, date, timedelta, render_template,
    request, redirect, url_for, session, flash,
    abort, traceback
)

from app.services.common import (
    query, execute, audit, notify, login_required,
    form_data, save_uploaded_photo, save_claim_evidence
)

from app.services.otp_service import create_otp, verify_otp


PROGRAM_STUDI = (
    'Biologi',
    'Fisika',
    'Ilmu Lingkungan',
    'Kimia',
    'Matematika',
    'Statistika',
)


# ==================================================
# 1. REGISTRASI
# ==================================================


@app.route('/register', methods=['GET', 'POST'])
def register():

    if request.method == 'POST':

        name = request.form.get('nama', '').strip()
        email = request.form.get('email', '').strip().lower()
        prodi = request.form.get('program_studi', '')
        pw = request.form.get('password', '')
        confirm = request.form.get('password_confirm', '')

        if not name or len(name) > 100:
            flash(
                'Nama lengkap wajib diisi, maksimal 100 karakter.',
                'danger'
            )

        elif len(email) > 100 or not re.fullmatch(
            r'[^@\s]+@[^@\s]+\.[^@\s]+', email
        ):
            flash('Format email tidak valid.', 'danger')

        elif prodi not in PROGRAM_STUDI:
            flash('Silakan pilih program studi.', 'danger')

        elif len(pw) < 8 or len(pw.encode('utf-8')) > 72:
            flash(
                'Kata sandi minimal 8 karakter dan maksimal 72 byte.',
                'danger'
            )

        elif pw != confirm:
            flash(
                'Konfirmasi kata sandi tidak sesuai.',
                'danger'
            )

        elif query(
            'SELECT id_user FROM app_user WHERE email=%s',
            (email,), True
        ):
            flash('Email sudah terdaftar.', 'danger')

        else:
            try:
                uid = execute(
                    """
                    INSERT INTO app_user
                    (
                        nama_lengkap,
                        email,
                        program_studi,
                        password_hash,
                        role,
                        email_terverifikasi
                    )
                    VALUES (%s, %s, %s, %s, 'pelapor', 0)
                    """,
                    (
                        name,
                        email,
                        prodi,
                        bcrypt.generate_password_hash(pw).decode()
                    )
                )

            except Exception:
                mysql.connection.rollback()
                app.logger.exception('Registrasi gagal')

                flash(
                    'Registrasi gagal. Silakan coba kembali.',
                    'danger'
                )

                return render_template(
                    'auth/register.html',
                    program_studi=PROGRAM_STUDI
                )

            session.clear()
            session['pending_uid'] = uid

            try:
                audit(
                    'registrasi',
                    'APP_USER',
                    uid,
                    'Akun Pelapor dibuat'
                )

                if create_otp(uid, email):
                    flash(
                        'Kode OTP telah dikirim ke email Anda.',
                        'success'
                    )

                else:
                    flash(
                        'OTP belum berhasil dikirim. '
                        'Silakan coba kirim ulang setelah 60 detik.',
                        'warning'
                    )

            except Exception:
                app.logger.exception('Pengiriman OTP gagal')

                flash(
                    'Akun berhasil dibuat, tetapi pengiriman OTP gagal. '
                    'Silakan kirim ulang.',
                    'warning'
                )

            return redirect(url_for('verify_email'))

    return render_template(
        'auth/register.html',
        program_studi=PROGRAM_STUDI
    )


# ==================================================
# 2. LOGIN
# ==================================================

@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        email = request.form.get('email', '').lower().strip()
        pw = request.form.get('password', '')

        u = query(
            'SELECT * FROM app_user WHERE email=%s',
            (email,), True
        )

        now = datetime.now()

        if u and u['terkunci_hingga'] and (
            u['terkunci_hingga'] > now
        ):
            flash(
                'Akun terkunci sementara. Coba kembali setelah 15 menit.',
                'danger'
            )

        elif (
            u
            and u['status_akun'] == 'aktif'
            and len(pw.encode('utf-8')) <= 72
            and bcrypt.check_password_hash(
                u['password_hash'], pw
            )
        ):

            session.clear()

            execute(
                """
                UPDATE app_user
                SET percobaan_gagal=0,
                    terkunci_hingga=NULL
                WHERE id_user=%s
                """,
                (u['id_user'],)
            )

            # Pelapor wajib melakukan verifikasi email.
            if (
                u['role'] == 'pelapor'
                and not u['email_terverifikasi']
            ):
                session['pending_uid'] = u['id_user']

                flash(
                    'Silakan verifikasi email terlebih dahulu.',
                    'warning'
                )

                return redirect(url_for('verify_email'))

            session['uid'] = u['id_user']

            execute(
                """
                UPDATE app_user
                SET last_login=NOW()
                WHERE id_user=%s
                """,
                (u['id_user'],)
            )

            audit(
                'login',
                'APP_USER',
                u['id_user'],
                'Login berhasil'
            )

            return redirect(
                url_for(
                    'admin_dashboard'
                    if u['role'] == 'pengelola'
                    else 'dashboard'
                )
            )

        else:

            if u and u['status_akun'] == 'aktif':

                n = u['percobaan_gagal'] + 1

                lock = (
                    now + timedelta(minutes=15)
                    if n >= 5
                    else None
                )

                execute(
                    """
                    UPDATE app_user
                    SET percobaan_gagal=%s,
                        terkunci_hingga=%s
                    WHERE id_user=%s
                    """,
                    (
                        0 if lock else n,
                        lock,
                        u['id_user']
                    )
                )

            flash(
                'Email atau kata sandi tidak sesuai.',
                'warning'
            )

    return render_template(
        'auth/login.html',
        mode='login'
    )


# ==================================================
# 3. VERIFIKASI EMAIL
# ==================================================

@app.route('/verify-email', methods=['GET', 'POST'])
def verify_email():

    uid = session.get('pending_uid')

    if not uid:
        return redirect(url_for('login'))

    user = query(
        """
        SELECT id_user, email,
               email_terverifikasi, status_akun
        FROM app_user
        WHERE id_user=%s
        """,
        (uid,), True
    )

    if (
        not user
        or user['email_terverifikasi']
        or user['status_akun'] != 'aktif'
    ):
        session.pop('pending_uid', None)
        return redirect(url_for('login'))

    if request.method == 'POST':

        otp = request.form.get('otp', '').strip()

        try:
            success, message = verify_otp(uid, otp)

        except Exception:
            app.logger.exception('Verifikasi OTP gagal')
            flash(
                'Terjadi kesalahan. Silakan coba kembali.',
                'danger'
            )

            return redirect(url_for('verify_email'))

        if success:

            session.pop('pending_uid', None)

            try:
                audit(
                    'verifikasi_email',
                    'APP_USER',
                    uid,
                    'Email berhasil diverifikasi'
                )
            except Exception:
                app.logger.exception('Audit verifikasi gagal')

            flash(
                'Email berhasil diverifikasi. Silakan login.',
                'success'
            )

            return redirect(url_for('login'))

        flash(message, 'danger')

    return render_template(
        'auth/verify_email.html',
        email=user['email']
    )


# ==================================================
# 4. KIRIM ULANG OTP
# ==================================================

@app.route('/resend-otp', methods=['POST'])
def resend_otp():

    uid = session.get('pending_uid')

    if not uid:
        return redirect(url_for('login'))

    user = query(
        """
        SELECT id_user, email,
               email_terverifikasi, status_akun
        FROM app_user
        WHERE id_user=%s
        """,
        (uid,), True
    )

    if (
        not user
        or user['email_terverifikasi']
        or user['status_akun'] != 'aktif'
    ):
        session.pop('pending_uid', None)
        return redirect(url_for('login'))

    try:

        if create_otp(uid, user['email']):
            flash(
                'Kode OTP baru telah dikirim.',
                'success'
            )

        else:
            flash(
                'OTP belum dapat dikirim. Silakan coba kembali setelah 60 detik.',
                'warning'
            )

    except Exception:

        app.logger.exception('Pengiriman ulang OTP gagal')

        flash(
            'Pengiriman OTP gagal. Silakan coba kembali.',
            'danger'
        )

    return redirect(url_for('verify_email'))


# ==================================================
# 5. LOGOUT
# ==================================================

@app.route('/logout', methods=['POST'])
def logout():

    session.clear()

    flash('Kamu telah keluar.', 'info')

    return redirect(url_for('index'))

# ==================================================
# 6. LUPA DAN RESET KATA SANDI
# ==================================================

from app.services.email_service import send_email

from app.services.reset_service import (
    create_reset_token,
    validate_reset_token,
    reset_user_password
)


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():

    if request.method == 'POST':

        email = request.form.get(
            'email', ''
        ).strip().lower()

        user = query(
            """
            SELECT id_user, email
            FROM app_user
            WHERE email=%s
            AND status_akun='aktif'
            AND email_terverifikasi=1
            """,
            (email,), True
        )

        if user:
            try:
                token = create_reset_token(
                    user['id_user']
                )

                if token:

                    base_url = app.config['APP_BASE_URL'].rstrip('/')

                    reset_link = base_url + url_for(
                        'reset_password',
                        token=token
                    )

                    subject = "Reset Kata Sandi LOCATE MIPA"

                    body = (
                        "Halo, pengguna LOCATE MIPA!\n\n"
                        "Kami menerima permintaan reset kata sandi.\n\n"
                        "Silakan buka tautan berikut:\n"
                        f"{reset_link}\n\n"
                        "Tautan berlaku selama 15 menit "
                        "dan hanya dapat digunakan satu kali.\n\n"
                        "Jika Anda tidak meminta reset kata sandi, "
                        "abaikan email ini.\n\n"
                        "Salam,\n"
                        "Tim LOCATE MIPA"
                    )

                    if not send_email(
                        user['email'], subject, body
                    ):
                        app.logger.warning(
                            'Pengiriman email reset gagal'
                        )

            except Exception:
                app.logger.exception(
                    'Permintaan reset kata sandi gagal'
                )

        flash(
            'Jika email terdaftar dan telah diverifikasi, '
            'tautan reset akan dikirim ke email Anda.',
            'info'
        )

        return redirect(url_for('login'))

    return render_template(
        'auth/forgot_password.html'
    )


@app.route(
    '/reset-password/<token>',
    methods=['GET', 'POST']
)
def reset_password(token):

    if not validate_reset_token(token):

        flash(
            'Tautan reset tidak valid atau sudah kedaluwarsa.',
            'danger'
        )

        return redirect(url_for('forgot_password'))

    if request.method == 'POST':

        pw = request.form.get('password', '')

        confirm = request.form.get(
            'password_confirm', ''
        )

        if len(pw) < 8:

            flash(
                'Kata sandi minimal 8 karakter.',
                'danger'
            )

        elif len(pw.encode('utf-8')) > 72:

            flash(
                'Kata sandi maksimal 72 byte.',
                'danger'
            )

        elif pw != confirm:

            flash(
                'Konfirmasi kata sandi tidak sesuai.',
                'danger'
            )

        else:
            try:

                if reset_user_password(token, pw):

                    session.clear()

                    flash(
                        'Kata sandi berhasil diperbarui. '
                        'Silakan login kembali.',
                        'success'
                    )

                    return redirect(url_for('login'))

                flash(
                    'Tautan reset sudah tidak berlaku.',
                    'danger'
                )

                return redirect(
                    url_for('forgot_password')
                )

            except Exception:

                app.logger.exception(
                    'Reset kata sandi gagal'
                )

                flash(
                    'Reset kata sandi gagal. '
                    'Silakan coba kembali.',
                    'danger'
                )

    response = app.make_response(
        render_template('auth/reset_password.html')
    )

    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Cache-Control'] = 'no-store'

    return response
