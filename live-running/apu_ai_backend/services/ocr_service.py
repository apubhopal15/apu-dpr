import io

import pytesseract
from PIL import Image


def ocr_image_bytes(data: bytes) -> str:
    img = Image.open(io.BytesIO(data))
    return pytesseract.image_to_string(img, lang="eng").strip()
