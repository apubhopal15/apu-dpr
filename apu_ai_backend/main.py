from fastapi import FastAPI

from .routers import ai, documents, drawings

app = FastAPI(title="APU AI Backend Skeleton", version="1.0.0")

app.include_router(ai.router, prefix="/ai", tags=["AI"])
app.include_router(documents.router, prefix="/documents", tags=["Documents"])
app.include_router(drawings.router, prefix="/drawings", tags=["Drawings"])


@app.get("/health")
def health():
    return {"ok": True, "service": "apu-ai-backend"}
