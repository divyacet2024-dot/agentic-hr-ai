from pathlib import Path
import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
STATIC_DIR = BACKEND_DIR / "static"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")

from api.auth import router as auth_router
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
from api.integrations import router as integrations_router
from api.internship_imports import router as internship_imports_router
from api.internship_integrations import router as internship_integrations_router
from api.candidate_profiles import router as candidate_profiles_router
from api.careers import router as careers_router
from api.scheduling import router as scheduling_router
from api.dashboard import router as dashboard_router
from api.compliance import router as compliance_router
from api.candidate_recruitment import router as candidate_recruitment_router
from api.careers import router as careers_router
from api.assistant import router as assistant_router
from api.interviews import router as interviews_router
from api.intake import router as intake_router
from api.applicant_tracking import router as applicant_tracking_router
from api.demo import router as demo_router
from services.applicant_tracking_service import ApplicantTrackingService, default_sync_interval_seconds
from services.scheduling_service import SchedulingService
from services.worker_lock import background_jobs_enabled, job_lock

from auth import require_permissions, AuthorizationMiddleware
from tenancy import TenantMiddleware

ROOT_DIR = Path(__file__).resolve().parent.parent

# CORS configuration - Allow frontend origins
ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:3002",
    "http://localhost:3003",
    "http://localhost:3004",
    "http://localhost:3005",

    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
    "http://127.0.0.1:3002",
    "http://127.0.0.1:3003",
    "http://127.0.0.1:3004",
    "http://127.0.0.1:3005",
]
app = FastAPI(
    title="Agentic HR AI",
    description="Interactive AI-powered recruitment workspace",
    version="1.0.0",
)
logger = logging.getLogger(__name__)
_applicant_sync_task: asyncio.Task | None = None
_daily_reminder_task: asyncio.Task | None = None

# Add CORS middleware - MUST be added before other middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
    max_age=3600,
)

# Add authorization middleware for dashboard protection
# This middleware checks authentication for protected paths
app.add_middleware(AuthorizationMiddleware)

# Tenant resolution is registered LAST so it is the OUTERMOST middleware
# (Starlette runs the most recently added wrapper first). Every downstream
# layer -- authorization, services, and the audit log -- therefore sees the
# correct tenant already bound to the request context.
app.add_middleware(TenantMiddleware)

# Public auth router (login/refresh/logout/me/status) — NOT protected.
app.include_router(auth_router)

# Protected routers — RBAC enforced via router-level dependencies.
# These are additive: every existing route path/method/response is unchanged.
app.include_router(
    upload_router,
    dependencies=[Depends(require_permissions(["recruitment.run"]))],
)
app.include_router(
    parser_router,
    dependencies=[Depends(require_permissions(["recruitment.run"]))],
)
app.include_router(
    recruitment_router,
    dependencies=[Depends(require_permissions(["recruitment.run"]))],
)
app.include_router(
    voice_screening_router,
    dependencies=[Depends(require_permissions(["voice.use"]))],
)
app.include_router(
    voice_assistant_router,
    dependencies=[Depends(require_permissions(["voice.use"]))],
)
app.include_router(
    engagement_router,
    dependencies=[Depends(require_permissions(["engagement.send"]))],
)
app.include_router(
    offer_ocr_router,
    dependencies=[Depends(require_permissions(["documents.manage"]))],
)
app.include_router(
    zero_knowledge_router,
    dependencies=[Depends(require_permissions(["recruitment.run"]))],
)
app.include_router(
    mcp_router,
    dependencies=[Depends(require_permissions(["mcp.call"]))],
)
app.include_router(
    knowledge_router,
    dependencies=[Depends(require_permissions(["rag.query"]))],
)
app.include_router(
    analytics_router,
    dependencies=[Depends(require_permissions(["analytics.view"]))],
)
# Enterprise Integration Platform (Phase 10) — additive router.
# List/plan endpoints are public; health/execute are guarded per-endpoint.
app.include_router(integrations_router)
app.include_router(internship_imports_router)
app.include_router(internship_integrations_router)
app.include_router(candidate_profiles_router)
app.include_router(careers_router)
app.include_router(candidate_recruitment_router)
app.include_router(careers_router)  # Public careers page (no auth)
app.include_router(scheduling_router)
app.include_router(dashboard_router)
app.include_router(compliance_router)
app.include_router(assistant_router)
app.include_router(interviews_router)
app.include_router(intake_router)
app.include_router(applicant_tracking_router)
app.include_router(demo_router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


async def _sync_applicants(interval_seconds: int) -> None:
    while True:
        # Only one process may run a pass. Without this, every uvicorn worker
        # syncs the same sources and duplicates applicant records.
        if job_lock.try_run("applicant_source_sync", ttl_seconds=max(interval_seconds, 60)):
            try:
                await asyncio.to_thread(ApplicantTrackingService().sync_enabled, actor_id="system")
            except Exception:
                logger.exception("Scheduled applicant source sync failed.")
        else:
            logger.debug("Applicant source sync skipped: another worker holds the lock.")
        await asyncio.sleep(interval_seconds)



async def _run_daily_interview_reminders() -> None:
    zone = ZoneInfo("Asia/Kolkata")
    while True:
        now = datetime.now(zone)
        next_run = now.replace(hour=9, minute=0, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)
        await asyncio.sleep((next_run - now).total_seconds())
        # The lock is what stops Reminder #1, #2, #3, #4: with N workers only one
        # process reaches send_reminders() for a given day.
        if not job_lock.try_run("interview_reminders", ttl_seconds=6 * 3600):
            logger.info("Interview reminder pass skipped: another worker holds the lock.")
            continue
        try:
            results = await asyncio.to_thread(SchedulingService().send_reminders)
            logger.info("Daily interview reminder pass completed: %s reminders", len(results))
        except Exception:
            logger.exception("Daily interview reminder pass failed.")



@app.on_event("startup")
async def start_applicant_source_sync() -> None:
    global _applicant_sync_task, _daily_reminder_task
    if not background_jobs_enabled():
        logger.info(
            "In-process background jobs are disabled (BACKGROUND_JOBS_ENABLED=false)."
        )
        return
    if _applicant_sync_task is None:
        _applicant_sync_task = asyncio.create_task(_sync_applicants(default_sync_interval_seconds()))
    if _daily_reminder_task is None:
        _daily_reminder_task = asyncio.create_task(_run_daily_interview_reminders())



@app.on_event("shutdown")
async def stop_applicant_source_sync() -> None:
    global _applicant_sync_task, _daily_reminder_task
    for task in (_applicant_sync_task, _daily_reminder_task):
        if task is None:
            continue
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    _applicant_sync_task = None
    _daily_reminder_task = None


@app.get("/")
def home():
    return {
        "message": "Welcome to Agentic HR AI 🚀",
        "status": "Backend Running Successfully",
    }


@app.get("/health")
def health():
    """Liveness plus the readiness signals an enterprise deploy must verify."""
    from services.audit_service import audit_service
    from services.pii_token_store import pii_token_store
    from tenancy import tenancy_strict

    return {
        "status": "Healthy",
        "server": "Running",
        "environment_ready": bool(os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")),
        "tenancy": {
            "strict": tenancy_strict(),
            "header": "X-Tenant-Id",
        },
        "audit": audit_service.status(),
        "pii_token_store": pii_token_store.status(),
        "background_jobs": {
            "enabled": background_jobs_enabled(),
            "lock_backend": job_lock.backend,
        },
    }



@app.get("/dashboard")
def dashboard():
    """Serve the interactive recruitment dashboard UI.
    
    Note: Dashboard access is protected via AuthorizationMiddleware.
    Users must be authenticated with a valid JWT token to access.
    """
    return FileResponse(STATIC_DIR / "index.html")


