import re
import uuid
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.config import settings
from app.db.storage import get_video_by_video_id, save_video
from app.services.gemini_client import (
    GeminiAnalysisError,
    GeminiConfigError,
    GeminiQuotaError,
    YouTubeInaccessibleError,
    analyze_meta_ai_text,
    analyze_video_file,
    analyze_youtube_url,
)
from app.services.meta_import import (
    InvalidInstagramUrlError,
    MissingInstagramUrlError,
    extract_instagram_url_from_text,
    validate_instagram_url,
)
from app.services.search import build_searchable_text, generate_embedding
from app.services.youtube import YouTubeValidationError, fetch_youtube_metadata

router = APIRouter(prefix="/api/analyze", tags=["analyze"])

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
SINGLE_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


class AnalyzeYouTubeRequest(BaseModel):
    url: str


class UnifiedSaveRequest(BaseModel):
    content: str
    instagram_url: Optional[str] = None


def _is_single_youtube_url(text: str) -> bool:
    cleaned = text.strip()
    if not SINGLE_URL_RE.match(cleaned):
        return False
    host = (urlparse(cleaned).hostname or "").lower()
    return any(d in host for d in ("youtube.com", "youtu.be", "youtube-nocookie.com"))


def _analyze_and_store_youtube(url: str) -> Dict[str, Any]:
    meta = fetch_youtube_metadata(url)
    existing = get_video_by_video_id(meta.video_id)
    if existing:
        existing["already_saved"] = True
        return existing

    result = analyze_youtube_url(meta)
    searchable_text = build_searchable_text(result)
    embedding = generate_embedding(searchable_text)
    saved = save_video(result, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


def _analyze_and_store_meta_ai(raw_text: str, override_url: Optional[str]) -> Dict[str, Any]:
    candidate_url = (override_url or "").strip() or extract_instagram_url_from_text(raw_text)
    if not candidate_url:
        raise MissingInstagramUrlError(
            "No Instagram URL found in the pasted text. Please enter the Instagram Reel URL below."
        )

    shortcode, canonical_url = validate_instagram_url(candidate_url)
    scoped_id = f"ig_{shortcode}"

    existing = get_video_by_video_id(scoped_id)
    if existing:
        existing["already_saved"] = True
        return existing

    # Optional creator hint if present in text
    creator_match = re.search(r"(?:Creator|Author|Account)\s*:\s*@?([A-Za-z0-9_.]+)", raw_text, re.IGNORECASE)
    author_hint = creator_match.group(1) if creator_match else None

    result = analyze_meta_ai_text(
        raw_text=raw_text,
        video_id=scoped_id,
        canonical_url=canonical_url,
        author_hint=author_hint,
    )
    searchable_text = build_searchable_text(result)
    embedding = generate_embedding(searchable_text)
    saved = save_video(result, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


def _analyze_and_store_file(temp_path: Path) -> Dict[str, Any]:
    result = analyze_video_file(temp_path)
    searchable_text = build_searchable_text(result)
    embedding = generate_embedding(searchable_text)
    saved = save_video(result, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


@router.post("/save")
async def unified_save_endpoint(payload: UnifiedSaveRequest):
    """
    Unified ingestion endpoint:
    - If content is a YouTube URL, analyze via native Gemini YouTube input.
    - Otherwise, treat as Meta AI Instagram analysis, extract/validate Instagram URL,
      and run Gemini structured analysis + embeddings identically to YouTube.
    """
    text = payload.content.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Please paste a YouTube URL or Meta AI analysis.")

    try:
        if _is_single_youtube_url(text):
            return await run_in_threadpool(_analyze_and_store_youtube, text)
        return await run_in_threadpool(_analyze_and_store_meta_ai, text, payload.instagram_url)
    except YouTubeValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InvalidInstagramUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingInstagramUrlError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc), "missing_url": True})
    except YouTubeInaccessibleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/youtube")
async def analyze_youtube_endpoint(payload: AnalyzeYouTubeRequest):
    """Validate a YouTube URL, prevent duplicates, analyze with Gemini, and save locally."""
    try:
        return await run_in_threadpool(_analyze_and_store_youtube, payload.url)
    except YouTubeValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except YouTubeInaccessibleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/video")
async def analyze_video_endpoint(file: UploadFile = File(...)):
    """Manual fallback: upload a local video file, analyze with Gemini, and save locally."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    temp_name = f"{uuid.uuid4().hex}{ext}"
    temp_path = settings.tmp_dir / temp_name
    max_bytes = settings.max_upload_mb * 1024 * 1024

    try:
        total_bytes = 0
        with temp_path.open("wb") as buffer:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum allowed size of {settings.max_upload_mb} MB.",
                    )
                buffer.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        return await run_in_threadpool(_analyze_and_store_file, temp_path)

    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GeminiQuotaError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        await file.close()
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
