from fastapi import APIRouter, File, UploadFile

from ..services.dxf_service import dxf_summary_bytes

router = APIRouter()


@router.post("/dxf-summary")
async def dxf_summary(file: UploadFile = File(...)):
    data = await file.read()
    return {"ok": True, "filename": file.filename, "summary": dxf_summary_bytes(data)}
