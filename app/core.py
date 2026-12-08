
# ==========================================
# CORE APPLICATION LOCATE MIPA
# ==========================================

import os
import re
import secrets
import string
import traceback

from datetime import datetime, date, timedelta
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    abort
)

from flask_mysqldb import MySQL
from flask_bcrypt import Bcrypt
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.utils import secure_filename

from config import Config


# ==========================================
# DIREKTORI UTAMA PROJECT
# ==========================================

BASE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..")
)


# ==========================================
# INISIALISASI APLIKASI FLASK
# ==========================================

app = Flask(
    __name__,
    template_folder=os.path.join(
        BASE_DIR, "templates"
    ),
    static_folder=os.path.join(
        BASE_DIR, "static"
    ),
    instance_path=os.path.join(
        BASE_DIR, "instance"
    )
)

app.config.from_object(Config)


# ==========================================
# KONFIGURASI KEAMANAN CSRF
# ==========================================

app.config["WTF_CSRF_ENABLED"] = True
app.config["WTF_CSRF_CHECK_DEFAULT"] = True
app.config["WTF_CSRF_TIME_LIMIT"] = 3600
app.config["WTF_CSRF_SSL_STRICT"] = True

csrf = CSRFProtect(app)


# ==========================================
# PENANGANAN KESALAHAN CSRF
# ==========================================

@app.errorhandler(CSRFError)
def handle_csrf_error(error):

    app.logger.warning(
        "CSRF validation failed: %s",
        error.description
    )

    return render_template(
        "errors/csrf.html"
    ), 400



# ==========================================
# INISIALISASI DATABASE DAN BCRYPT
# ==========================================

mysql = MySQL(app)
bcrypt = Bcrypt(app)


# ==========================================
# KONFIGURASI EKSTENSI FILE FOTO
# ==========================================

ALLOWED_EXTENSIONS = {
    "png",
    "jpg",
    "jpeg",
    "webp"
}


# ==========================================
# INISIALISASI FOLDER PENYIMPANAN
# ==========================================

os.makedirs(
    app.instance_path,
    exist_ok=True
)

os.makedirs(
    app.config["UPLOAD_FOLDER"],
    exist_ok=True
)

os.makedirs(
    app.config["CLAIM_EVIDENCE_FOLDER"],
    exist_ok=True
)
