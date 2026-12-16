from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from app.config import settings
from app.db.storage import (
    get_due_resurface_videos,
    get_latest_weekly_digest,
    get_resurface_row,
    load_all_for_search,
    load_videos_since,
    save_weekly_digest,
    update_resurface_schedule,
)
from app.services.gemini_client import GeminiConfigError
from app.services.search import cosine_similarity, generate_embedding

RESURFACE_INTERVALS_DAYS = [1, 3, 7, 30, 60]
STAGE_LABELS = {0: "Day 1", 1: "Day 3", 2: "Day 7", 3: "Day 30", 4: "Day 60"}


class ProjectMatchItem(BaseModel):
    id: int = Field(description="Saved video numeric ID.")
    how_it_helps: str = Field(description="1-2 sentences explaining how this saved item unblocks the project.")
    relevant_timestamp: Optional[str] = Field(default=None, description="Relevant MM:SS timestamp if available.")


class _ProjectModeLLMOutput(BaseModel):
    brief: str = Field(description="Concise, actionable unblocking brief synthesized ONLY from the saved items.")
    items: List[ProjectMatchItem] = Field(default_factory=list)


class _WeeklyDigestLLMOutput(BaseModel):
    summary: str = Field(description="Concise summary of what was saved this week.")
    connections: List[str] = Field(
        default_factory=list,
        description="2-5 concrete connections, recurring themes, or complementary ideas across the saved items.",
    )


def _get_client() -> genai.Client:
    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        raise GeminiConfigError(
            "GEMINI_API_KEY is not configured. Copy backend/.env.example to backend/.env and add your key."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def get_resurface_feed(limit: int = 3) -> List[Dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    due_items = get_due_resurface_videos(now_iso, limit=limit)
    cards = []
    for item in due_items:
        ideas = item.get("main_ideas") or []
        key_idea = ideas[0] if ideas else item.get("short_summary", "")
        stage = int(item.get("resurface_stage") or 0)
        cards.append(
            {
                "id": item["id"],
                "title": item["title"],
                "platform": item.get("platform", "youtube"),
                "channel_name": item.get("channel_name"),
                "original_url": item.get("original_url"),
                "thumbnail_url": item.get("thumbnail_url"),
                "key_idea": key_idea,
                "short_summary": item.get("short_summary", ""),
                "stage": stage,
                "stage_label": STAGE_LABELS.get(min(stage, 4), f"Stage {stage}"),
            }
        )
    return cards


def record_resurface_feedback(row_id: int, action: str) -> Optional[Dict[str, Any]]:
    row = get_resurface_row(row_id)
    if not row:
        return None

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    current_stage = int(row.get("resurface_stage") or 0)

    if action == "got_it":
        next_stage = min(current_stage + 1, len(RESURFACE_INTERVALS_DAYS) - 1)
        days = RESURFACE_INTERVALS_DAYS[next_stage]
        next_at = (now_dt + timedelta(days=days)).isoformat()
        update_resurface_schedule(row_id, next_at, next_stage, "active", now_iso)
        return {"id": row_id, "action": action, "stage": next_stage, "next_resurface_at": next_at, "status": "active"}

    if action == "snooze":
        next_at = (now_dt + timedelta(days=1)).isoformat()
        update_resurface_schedule(row_id, next_at, current_stage, "active", now_iso)
        return {"id": row_id, "action": action, "stage": current_stage, "next_resurface_at": next_at, "status": "active"}

    if action == "not_useful":
        update_resurface_schedule(row_id, None, current_stage, "dismissed", now_iso)
        return {"id": row_id, "action": action, "stage": current_stage, "next_resurface_at": None, "status": "dismissed"}

    raise ValueError("Invalid action. Must be 'got_it', 'snooze', or 'not_useful'.")


def run_project_mode(project_description: str, top_k: int = 5) -> Dict[str, Any]:
    cleaned = project_description.strip()
    if not cleaned:
        return {"brief": "", "items": []}

    saved_items = load_all_for_search()
    if not saved_items:
        return {
            "brief": "Your Second Brain is currently empty. Save a few YouTube videos or Meta AI analyses first.",
            "items": [],
        }

    query_vec = generate_embedding(cleaned)
    scored: List[Tuple[float, Dict[str, Any]]] = [
        (cosine_similarity(query_vec, item["embedding"]), item) for item in saved_items
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    candidates = scored[: max(top_k, 15)]

    candidate_map: Dict[int, Dict[str, Any]] = {}
    blocks = []
    for score, item in candidates:
        candidate_map[item["id"]] = item
        blocks.append(
            f"--- ITEM ID {item['id']} (platform={item.get('platform', 'youtube')}, sim={score:.3f}) ---\n"
            f"{item['searchable_text']}"
        )

    prompt = (
        "You are a proactive Second Brain assistant.\n"
        "STRICT RULE: Use ONLY the user's saved library items provided below. "
        "NEVER use outside knowledge or invent information from the open internet.\n\n"
        f"WHAT THE USER IS WORKING ON:\n\"\"\"\n{cleaned}\n\"\"\"\n\n"
        "Select ONLY the saved items that genuinely help unblock this project, explain how each helps, "
        "and write a concise, actionable brief grounded strictly in those saved items. "
        "If none of the saved items are relevant, say so honestly and return items=[].\n\n"
        + "\n\n".join(blocks)
    )

    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_ProjectModeLLMOutput,
                temperature=0.2,
            ),
        )
    except genai_errors.APIError as exc:
        raise RuntimeError(f"Gemini API temporarily unavailable: {exc}") from exc

    if not resp.text:
        return {"brief": "Could not generate project brief.", "items": []}

    parsed = _ProjectModeLLMOutput.model_validate_json(resp.text)
    enriched_items = []
    for m in parsed.items[:top_k]:
        src = candidate_map.get(m.id)
        if not src:
            continue
        enriched_items.append(
            {
                "id": src["id"],
                "title": src["title"],
                "platform": src.get("platform", "youtube"),
                "channel_name": src.get("channel_name"),
                "original_url": src.get("original_url"),
                "thumbnail_url": src.get("thumbnail_url"),
                "how_it_helps": m.how_it_helps,
                "relevant_timestamp": m.relevant_timestamp,
            }
        )

    return {"brief": parsed.brief, "items": enriched_items}


def generate_weekly_digest(days: int = 7) -> Dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    since_dt = now_dt - timedelta(days=days)
    week_start = since_dt.date().isoformat()
    week_end = now_dt.date().isoformat()

    recent_items = load_videos_since(since_dt.isoformat())
    if not recent_items:
        return save_weekly_digest(
            week_start=week_start,
            week_end=week_end,
            item_count=0,
            summary="No new items were saved in the past 7 days.",
            connections=[],
            video_ids=[],
        )

    blocks = []
    video_ids = []
    for item in recent_items:
        video_ids.append(item["id"])
        ideas = "; ".join(item.get("main_ideas") or [])
        tags = ", ".join(item.get("searchable_tags") or [])
        blocks.append(
            f"[{item['id']}] {item['title']} ({item.get('platform', 'youtube')})\n"
            f"Summary: {item.get('short_summary', '')}\n"
            f"Ideas: {ideas}\n"
            f"Tags: {tags}"
        )

    prompt = (
        "Summarize what the user saved in the past 7 days and identify concrete connections, "
        "shared themes, or complementary ideas across these saved items.\n"
        "STRICT RULE: Reference ONLY the saved items below. Do not invent external facts.\n\n"
        + "\n\n".join(blocks)
    )

    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_WeeklyDigestLLMOutput,
                temperature=0.2,
            ),
        )
    except genai_errors.APIError as exc:
        raise RuntimeError(f"Gemini API temporarily unavailable: {exc}") from exc

    if not resp.text:
        summary = f"Saved {len(recent_items)} items this week."
        connections: List[str] = []
    else:
        parsed = _WeeklyDigestLLMOutput.model_validate_json(resp.text)
        summary = parsed.summary
        connections = parsed.connections

    return save_weekly_digest(
        week_start=week_start,
        week_end=week_end,
        item_count=len(recent_items),
        summary=summary,
        connections=connections,
        video_ids=video_ids,
    )


def get_latest_digest() -> Optional[Dict[str, Any]]:
    return get_latest_weekly_digest()
