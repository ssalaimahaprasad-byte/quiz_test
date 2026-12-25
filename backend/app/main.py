"""Main FastAPI application entry point for Smart AI-Powered Online Quiz Application."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.auth.security import hash_password
from app.config import get_settings
from app.database import SessionLocal, engine, init_db
from app.models import Admin, AppSetting
from app.routes import (
    admin_dashboard,
    ai_generator,
    auth,
    questions,
    quizzes,
    reports,
    results,
    settings as settings_route,
    student_portal,
    students,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def _ensure_bootstrap_admin() -> None:
    """Create initial admin account only if admins table is empty."""
    cfg = get_settings()
    db = SessionLocal()
    try:
        if db.query(Admin).count() == 0:
            db.add(
                Admin(
                    username=cfg.DEFAULT_ADMIN_USERNAME,
                    email=cfg.DEFAULT_ADMIN_EMAIL,
                    full_name=cfg.DEFAULT_ADMIN_FULL_NAME,
                    password_hash=hash_password(cfg.DEFAULT_ADMIN_PASSWORD),
                    is_active=True,
                )
            )
            db.commit()
        # Ensure default institution setting exists
        if not db.query(AppSetting).filter(AppSetting.setting_key == "institution_name").first():
            db.add(AppSetting(setting_key="institution_name", setting_value=cfg.APP_NAME))
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _ensure_bootstrap_admin()
    yield


cfg = get_settings()

app = FastAPI(
    title=cfg.APP_NAME,
    version="1.0.0",
    description="Secure, AI-powered online quiz platform built with FastAPI, SQLAlchemy (Aiven Cloud MySQL), and Vanilla JS.",
    lifespan=lifespan,
)

# Security headers middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# Register API routers
app.include_router(auth.router)
app.include_router(admin_dashboard.router)
app.include_router(students.router)
app.include_router(questions.router)
app.include_router(ai_generator.router)
app.include_router(quizzes.router)
app.include_router(student_portal.router)
app.include_router(results.router)
app.include_router(reports.router)
app.include_router(settings_route.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "error", "database": str(exc)})
    return {
        "status": "ok",
        "app": cfg.APP_NAME,
        "database": db_status,
        "db_dialect": engine.dialect.name,
    }


# Serve Frontend Static Assets & HTML pages cleanly
if FRONTEND_DIR.exists():
    for folder in ("css", "js", "assets"):
        sub = FRONTEND_DIR / folder
        if sub.exists():
            app.mount(f"/{folder}", StaticFiles(directory=str(sub)), name=folder)

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    @app.get("/{page_name}.html", include_in_schema=False)
    def serve_html_page(page_name: str):
        allowed_pages = {
            "index",
            "login",
            "admin-dashboard",
            "student-dashboard",
            "quiz",
            "results",
        }
        if page_name in allowed_pages:
            target = FRONTEND_DIR / f"{page_name}.html"
            if target.exists():
                return FileResponse(str(target))
        return JSONResponse(status_code=404, content={"detail": "Page not found."})
