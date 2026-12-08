"""Inisialisasi aplikasi dan pendaftaran halaman."""
from app.core import app
from app.services import common
from app.routes import public, auth, pelapor, pengelola, errors
