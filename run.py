
"""
Entry point aplikasi LOCATE MIPA.
Mendukung lingkungan lokal dan deployment production.
"""

import os

from app import app


if __name__ == "__main__":

    port = int(os.getenv("PORT", "5002"))

    app.run(
        host="127.0.0.1",
        port=port,
        debug=False
    )
