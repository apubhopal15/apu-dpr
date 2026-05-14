from fastapi import APIRouter, File, UploadFile

from ..services.ocr_service import ocr_image_bytes
from ..services.pdf_service import pdf_text_bytes

router = APIRouter()


@router.post("/pdf-text")
async def pdf_text(file: UploadFile = File(...)):
    data = await file.read()
    return {"ok": True, "filename": file.filename, "text": pdf_text_bytes(data)}


@router.post("/ocr-image")
async def ocr_image(file: UploadFile = File(...)):
    data = await file.read()
    return {"ok": True, "filename": file.filename, "text": ocr_image_bytes(data)}
