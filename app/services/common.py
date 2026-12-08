
# Fungsi pendukung LOCATE MIPA:
# Unggahan, SQL, audit, notifikasi, dan akses.

from app.core import (
    app, mysql, os, secrets, secure_filename,
    session, redirect, url_for, abort, wraps
)

from io import BytesIO
from PIL import Image
from zipfile import ZipFile, BadZipFile


# ==================================================
# 1. KONFIGURASI UNGGAHAN
# ==================================================

ALLOWED_EXTENSIONS = {
    'png', 'jpg', 'jpeg', 'webp'
}

ALLOWED_EVIDENCE = {
    'jpg', 'jpeg', 'png', 'webp',
    'pdf', 'doc', 'docx'
}

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000

IMAGE_FORMATS = {
    'jpg': 'JPEG',
    'jpeg': 'JPEG',
    'png': 'PNG',
    'webp': 'WEBP'
}


# ==================================================
# 2. VALIDASI FILE
# ==================================================

def read_upload(file, allowed_extensions):

    filename = secure_filename(file.filename)

    if '.' not in filename:
        raise ValueError('Format file tidak valid.')

    ext = filename.rsplit('.', 1)[1].lower()

    if ext not in allowed_extensions:
        raise ValueError('Format file tidak didukung.')

    data = file.stream.read(MAX_FILE_SIZE + 1)

    if not data:
        raise ValueError('File tidak boleh kosong.')

    if len(data) > MAX_FILE_SIZE:
        raise ValueError('Ukuran file maksimal 5 MB.')

    return ext, data


def validate_image(data, ext):

    try:
        with Image.open(BytesIO(data)) as image:

            if image.format != IMAGE_FORMATS[ext]:
                raise ValueError(
                    'Isi foto tidak sesuai dengan format file.'
                )

            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError(
                    'Resolusi foto terlalu besar.'
                )

            image.verify()

        with Image.open(BytesIO(data)) as image:
            image.load()

    except ValueError:
        raise

    except Exception:
        raise ValueError(
            'Foto tidak valid atau mengalami kerusakan.'
        )


def validate_document(data, ext):

    if ext == 'pdf':

        if not data.startswith(b'%PDF-'):
            raise ValueError('File PDF tidak valid.')

    elif ext == 'doc':

        signature = bytes.fromhex(
            'D0CF11E0A1B11AE1'
        )

        if not data.startswith(signature):
            raise ValueError('File DOC tidak valid.')

    elif ext == 'docx':

        try:
            with ZipFile(BytesIO(data)) as archive:

                names = set(archive.namelist())

                required = {
                    '[Content_Types].xml',
                    'word/document.xml'
                }

                if not required.issubset(names):
                    raise ValueError(
                        'File DOCX tidak valid.'
                    )

        except BadZipFile:
            raise ValueError('File DOCX tidak valid.')


# ==================================================
# 3. PENYIMPANAN FOTO BARANG
# ==================================================

def save_uploaded_photo(file, required=False):

    if not file or not file.filename:

        if required:
            raise ValueError(
                'Foto barang wajib diunggah.'
            )

        return None

    ext, data = read_upload(
        file, ALLOWED_EXTENSIONS
    )

    validate_image(data, ext)

    folder = app.config['UPLOAD_FOLDER']

    os.makedirs(folder, exist_ok=True)

    new_filename = (
        secrets.token_hex(16) + '.' + ext
    )

    file_path = os.path.join(
        folder, new_filename
    )

    with open(file_path, 'xb') as output:
        output.write(data)

    return 'uploads/' + new_filename


# ==================================================
# 4. PENYIMPANAN BUKTI KEPEMILIKAN
# ==================================================

def save_claim_evidence(file):

    if not file or not file.filename:
        return None

    ext, data = read_upload(
        file, ALLOWED_EVIDENCE
    )

    if ext in ALLOWED_EXTENSIONS:
        validate_image(data, ext)

    else:
        validate_document(data, ext)

    folder = app.config['CLAIM_EVIDENCE_FOLDER']

    os.makedirs(folder, exist_ok=True)

    new_filename = (
        secrets.token_hex(16) + '.' + ext
    )

    file_path = os.path.join(
        folder, new_filename
    )

    with open(file_path, 'xb') as output:
        output.write(data)

    return 'claim_evidence/' + new_filename


# ==================================================
# 5. QUERY DATABASE
# ==================================================

def query(sql, args=(), one=False):

    cur = mysql.connection.cursor()

    try:

        cur.execute(sql, args)

        return (
            cur.fetchone()
            if one
            else cur.fetchall()
        )

    finally:
        cur.close()


# ==================================================
# 6. EKSEKUSI DATABASE
# ==================================================

def execute(sql, args=()):

    conn = mysql.connection
    cur = conn.cursor()

    try:

        cur.execute(sql, args)

        ident = cur.lastrowid

        conn.commit()

        return ident

    except Exception:

        conn.rollback()
        raise

    finally:

        cur.close()


# ==================================================
# 7. AUDIT LOG
# ==================================================

def audit(action, entity, entity_id=None, detail=None):

    execute(
        """
        INSERT INTO audit_log
        (
            id_user,
            aksi,
            entitas,
            id_entitas,
            keterangan
        )
        VALUES (%s, %s, %s, %s, %s)
        """,
        (
            session.get('uid'),
            action,
            entity,
            entity_id,
            detail
        )
    )


# ==================================================
# 8. NOTIFIKASI
# ==================================================

def notify(
    uid,
    title,
    message,
    kind='sistem',
    ref_type=None,
    ref_id=None
):

    execute(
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
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            uid,
            kind,
            title,
            message,
            ref_type,
            ref_id
        )
    )


# ==================================================
# 9. KONTROL AKSES
# ==================================================

def login_required(role=None):

    def deco(fn):

        @wraps(fn)
        def wrapped(*a, **kw):

            if not session.get('uid'):
                return redirect(url_for('login'))

            user = query(
                """
                SELECT *
                FROM app_user
                WHERE id_user=%s
                """,
                (session['uid'],),
                True
            )

            if not user or user['status_akun'] != 'aktif':

                session.clear()
                abort(403)

            if role and user['role'] != role:
                abort(403)

            return fn(*a, **kw)

        return wrapped

    return deco


# ==================================================
# 10. DATA PENGGUNA GLOBAL
# ==================================================

@app.context_processor
def globals():

    current_user = None

    if session.get('uid'):

        current_user = query(
            """
            SELECT id_user, nama_lengkap, role
            FROM app_user
            WHERE id_user=%s
            AND status_akun='aktif'
            """,
            (session['uid'],),
            True
        )

    return {
        'current_user': current_user
    }


# ==================================================
# 11. DATA FORMULIR
# ==================================================

def form_data():

    return (
        query(
            """
            SELECT *
            FROM category
            WHERE status_aktif=1
            """
        ),

        query(
            """
            SELECT *
            FROM campus_location
            WHERE status_aktif=1
            """
        )
    )
