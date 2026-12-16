import secrets
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.config import settings
from app.db.storage import save_video
from app.routers.analyze import _analyze_and_store_meta_ai, _analyze_and_store_youtube, _is_single_youtube_url
from app.services.auth import AUTH_COOKIE_NAME, is_password_enabled, verify_session_token
from app.services.gemini_client import (
    GeminiAnalysisError,
    GeminiConfigError,
    GeminiQuotaError,
    YouTubeInaccessibleError,
    analyze_quick_note,
    analyze_voice_note,
)
from app.services.meta_import import extract_instagram_url_from_text
from app.services.search import build_searchable_text, generate_embedding

router = APIRouter(prefix="/api/capture", tags=["capture"])

AUDIO_MIME_MAP = {
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".mp3": "audio/mp3",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}


class QuickNoteRequest(BaseModel):
    text: str
    title: Optional[str] = None


class ShortcutCaptureRequest(BaseModel):
    url: Optional[str] = None
    text: Optional[str] = None
    title: Optional[str] = None


def _store_quick_note(text: str, title: Optional[str]) -> Dict[str, Any]:
    result = analyze_quick_note(text, title_hint=title)
    searchable_text = build_searchable_text(result)
    embedding = generate_embedding(searchable_text)
    saved = save_video(result, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


def _store_voice_note(audio_bytes: bytes, mime_type: str) -> Dict[str, Any]:
    result = analyze_voice_note(audio_bytes, mime_type=mime_type)
    searchable_text = build_searchable_text(result)
    embedding = generate_embedding(searchable_text)
    saved = save_video(result, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


@router.post("/note")
async def capture_quick_note(payload: QuickNoteRequest):
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Note text cannot be empty.")
    try:
        return await run_in_threadpool(_store_quick_note, payload.text, payload.title)
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/voice")
async def capture_voice_note(file: UploadFile = File(...)):
    data = await file.read()
    await file.close()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded audio is empty.")
    if len(data) > 4_500_000:
        raise HTTPException(status_code=413, detail="Audio exceeds 4.5 MB limit.")

    filename = (file.filename or "voice.webm").lower()
    mime = file.content_type or "audio/webm"
    for ext, mapped in AUDIO_MIME_MAP.items():
        if filename.endswith(ext):
            mime = mapped
            break

    try:
        return await run_in_threadpool(_store_voice_note, data, mime)
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/shortcut")
async def ios_shortcut_capture(
    payload: ShortcutCaptureRequest,
    request: Request,
    x_capture_token: str = Header(default=""),
    authorization: str = Header(default=""),
):
    """
    iOS Share Sheet / Apple Shortcut endpoint.
    Authenticates via CAPTURE_TOKEN (X-Capture-Token or Bearer) OR an unlocked session cookie.
    """
    bearer = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    provided_token = x_capture_token.strip() or bearer

    cookie_ok = verify_session_token(request.cookies.get(AUTH_COOKIE_NAME, ""))
    token_ok = bool(
        settings.capture_token and provided_token and secrets.compare_digest(provided_token, settings.capture_token)
    )
    if is_password_enabled() and not (cookie_ok or token_ok):
        raise HTTPException(status_code=401, detail="Invalid or missing capture token.")

    url_val = (payload.url or "").strip()
    text_val = (payload.text or "").strip()
    combined = f"{url_val}\n{text_val}".strip()
    if not combined:
        raise HTTPException(status_code=400, detail="Provide 'url' or 'text'.")

    try:
        if url_val and _is_single_youtube_url(url_val):
            return await run_in_threadpool(_analyze_and_store_youtube, url_val)
        if not url_val and _is_single_youtube_url(text_val):
            return await run_in_threadpool(_analyze_and_store_youtube, text_val)
        if extract_instagram_url_from_text(combined):
            return await run_in_threadpool(_analyze_and_store_meta_ai, combined, url_val or None)
        return await run_in_threadpool(_store_quick_note, combined, payload.title)
    except YouTubeInaccessibleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
