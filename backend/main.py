from pathlib import Path
import os
import sys

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from api.parser import router as parser_router
from api.recruitment import router as recruitment_router
from api.upload import router as upload_router
from api.voice_screening import router as voice_screening_router
from api.voice_assistant import router as voice_assistant_router
from api.engagement import router as engagement_router
from api.offer_ocr import router as offer_ocr_router
from api.zero_knowledge import router as zero_knowledge_router
from api.mcp import router as mcp_router
from api.knowledge import router as knowledge_router
from api.analytics import router as analytics_router

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
STATIC_DIR = BACKEND_DIR / "static"

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")

app = FastAPI(
    title="Agentic HR AI",
    description="Interactive AI-powered recruitment workspace",
    version="1.0.0",
)

app.include_router(upload_router)
app.include_router(parser_router)
app.include_router(recruitment_router)
app.include_router(voice_screening_router)
app.include_router(voice_assistant_router)
app.include_router(engagement_router)
app.include_router(offer_ocr_router)
app.include_router(zero_knowledge_router)
app.include_router(mcp_router)
app.include_router(knowledge_router)
app.include_router(analytics_router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def home():
    return {
        "message": "Welcome to Agentic HR AI 🚀",
        "status": "Backend Running Successfully",
    }


@app.get("/health")
def health():
    return {
        "status": "Healthy",
        "server": "Running",
        "environment_ready": bool(os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")),
    }


@app.get("/dashboard")
def dashboard():
    """Serve the interactive recruitment dashboard UI."""
    return FileResponse(STATIC_DIR / "index.html")