from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db.storage import get_video_by_video_id, save_video
from app.services.gemini_client import GeminiConfigError
from app.services.meta_import import (
    EmptyImportTextError,
    InvalidInstagramUrlError,
    MissingInstagramUrlError,
    parse_meta_ai_text,
)
from app.services.search import build_searchable_text, generate_embedding

router = APIRouter(prefix="/api/import/meta-ai", tags=["import"])


class MetaAIImportRequest(BaseModel):
    text: str
    instagram_url: Optional[str] = None


def _confirm_and_store(text: str, instagram_url: Optional[str]) -> Dict[str, Any]:
    parsed = parse_meta_ai_text(text, override_url=instagram_url)
    assert parsed.video_id is not None

    existing = get_video_by_video_id(parsed.video_id)
    if existing:
        existing["already_saved"] = True
        return existing

    searchable_text = build_searchable_text(parsed)
    embedding = generate_embedding(searchable_text)
    saved = save_video(parsed, searchable_text, embedding)
    saved["already_saved"] = False
    return saved


@router.post("/preview")
def preview_meta_ai_import(payload: MetaAIImportRequest):
    """Parse pasted Meta AI text and return a preview before saving."""
    try:
        parsed = parse_meta_ai_text(payload.text, override_url=payload.instagram_url)
        existing = get_video_by_video_id(parsed.video_id) if parsed.video_id else None
        return {
            "preview": parsed.model_dump(),
            "already_saved": bool(existing),
            "existing_id": existing["id"] if existing else None,
        }
    except EmptyImportTextError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingInstagramUrlError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc), "missing_url": True},
        )
    except InvalidInstagramUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/confirm")
async def confirm_meta_ai_import(payload: MetaAIImportRequest):
    """Generate local search embeddings and save the imported Meta AI analysis to SQLite."""
    try:
        return await run_in_threadpool(_confirm_and_store, payload.text, payload.instagram_url)
    except EmptyImportTextError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingInstagramUrlError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc), "missing_url": True},
        )
    except InvalidInstagramUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
