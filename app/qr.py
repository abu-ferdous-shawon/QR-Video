from io import BytesIO

from qrcode import QRCode
from qrcode.constants import ERROR_CORRECT_M
from qrcode.image.pil import PilImage
from qrcode.image.svg import SvgPathFillImage


def video_url(base_url: str, code: str) -> str:
    return f"{base_url.rstrip('/')}/v/{code}"


def render_qr_images(url: str) -> dict[str, bytes]:
    qr = QRCode(error_correction=ERROR_CORRECT_M)
    qr.add_data(url)
    images = {}
    for extension, factory in (("png", PilImage), ("svg", SvgPathFillImage)):
        with BytesIO() as buffer:
            qr.make_image(image_factory=factory).save(buffer)
            images[extension] = buffer.getvalue()
    return images
