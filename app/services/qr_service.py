# Layanan pembuatan QR Code LOCATE MIPA.

import base64
import qrcode

from io import BytesIO


def generate_qr_image(token):

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )

    qr.add_data(token)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color='black',
        back_color='white'
    )

    buffer = BytesIO()

    image.save(buffer, format='PNG')

    encoded = base64.b64encode(
        buffer.getvalue()
    ).decode('utf-8')

    return f'data:image/png;base64,{encoded}'