from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import settings
from app.db.storage import init_db
from app.routers.analyze import router as analyze_router
from app.routers.capture import router as capture_router
from app.routers.library import router as library_router
from app.routers.proactive import router as proactive_router
from app.services.auth import (
    AUTH_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    is_password_enabled,
    verify_password,
    verify_session_token,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="My Second Brain",
    description="Personal knowledge library for YouTube videos and Meta AI Instagram analyses, powered by Gemini.",
    version="0.6.0",
    lifespan=lifespan,
)

init_db()

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(analyze_router)
app.include_router(capture_router)
app.include_router(library_router)
app.include_router(proactive_router)


class LoginRequest(BaseModel):
    password: str


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if (
        path.startswith("/api/")
        and not path.startswith("/api/auth/")
        and not path.startswith("/api/cron/")
        and path != "/api/capture/shortcut"
    ):
        if is_password_enabled():
            token = request.cookies.get(AUTH_COOKIE_NAME, "")
            if not verify_session_token(token):
                return JSONResponse(status_code=401, content={"detail": "Authentication required."})
    return await call_next(request)


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request):
    if not verify_password(payload.password):
        return JSONResponse(status_code=401, content={"detail": "Incorrect password."})
    token = create_session_token()
    resp = JSONResponse(content={"authenticated": True})
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse(content={"authenticated": False})
    resp.delete_cookie(key=AUTH_COOKIE_NAME)
    return resp


@app.get("/api/auth/status")
def auth_status(request: Request):
    enabled = is_password_enabled()
    token = request.cookies.get(AUTH_COOKIE_NAME, "")
    return {"password_enabled": enabled, "authenticated": verify_session_token(token)}


@app.get("/health")
def health_check():
    api_key_configured = bool(
        settings.gemini_api_key and settings.gemini_api_key != "your_gemini_api_key_here"
    )
    storage_mode = (
        "supabase_postgres"
        if settings.database_url.strip()
        else ("ephemeral_tmp" if settings.is_vercel else "local_disk")
    )
    return {
        "status": "ok",
        "model": settings.gemini_model,
        "embedding_model": settings.embedding_model,
        "api_key_configured": api_key_configured,
        "storage_mode": storage_mode,
    }


@app.get("/manifest.webmanifest")
def pwa_manifest():
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def pwa_service_worker():
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


@app.get("/share-target")
def pwa_share_target(url: str = "", text: str = "", title: str = ""):
    from urllib.parse import urlencode
    qs = urlencode({"url": url, "text": text, "title": title})
    return RedirectResponse(url=f"/?{qs}")


@app.get("/")
def app_ui(request: Request):
    if is_password_enabled():
        token = request.cookies.get(AUTH_COOKIE_NAME, "")
        if not verify_session_token(token):
            return FileResponse(STATIC_DIR / "lock.html")
    return FileResponse(STATIC_DIR / "index.html")
