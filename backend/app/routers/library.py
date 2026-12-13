from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.db.storage import delete_video, get_video_by_id, list_videos
from app.services.gemini_client import GeminiConfigError
from app.services.search import semantic_search

router = APIRouter(prefix="/api", tags=["library"])


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5


@router.get("/videos")
def list_saved_videos(
    q: Optional[str] = Query(default=None, description="Optional text/tag filter"),
    limit: int = Query(default=100, ge=1, le=500),
):
    return {"videos": list_videos(limit=limit, tag_or_text=q)}


@router.get("/videos/{video_row_id}")
def get_saved_video(video_row_id: int):
    item = get_video_by_id(video_row_id)
    if not item:
        raise HTTPException(status_code=404, detail="Saved video not found.")
    return item


@router.delete("/videos/{video_row_id}")
def delete_saved_video(video_row_id: int):
    deleted = delete_video(video_row_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Saved video not found.")
    return {"deleted": True, "id": video_row_id}


@router.post("/search")
async def search_saved_videos(payload: SearchRequest):
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")
    try:
        matches = await run_in_threadpool(semantic_search, payload.query, payload.top_k)
        return {"query": payload.query, "results": [m.model_dump() for m in matches]}
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
