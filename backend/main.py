from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from api.parser import router as parser_router
from api.recruitment import router as recruitment_router
from api.upload import router as upload_router

app = FastAPI(
    title="Agentic HR AI",
    description="AI-powered Recruitment Assistant",
    version="1.0.0"
)

app.include_router(upload_router)
app.include_router(parser_router)
app.include_router(recruitment_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.get("/")
def home():
    return {
        "message": "Welcome to Agentic HR AI 🚀",
        "status": "Backend Running Successfully"
    }

@app.get("/health")
def health():
    return {
        "status": "Healthy",
        "server": "Running"
    }

@app.get("/dashboard")
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")