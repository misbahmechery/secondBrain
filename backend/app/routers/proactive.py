import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, Literal

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from pywebpush import WebPushException, webpush

from app.config import settings
from app.db.storage import (
    backfill_missing_resurface_dates,
    delete_push_subscription,
    list_push_subscriptions,
    save_push_subscription,
)
from app.services.gemini_client import GeminiConfigError
from app.services.proactive import (
    generate_weekly_digest,
    get_latest_digest,
    get_resurface_feed,
    record_resurface_feedback,
    run_project_mode,
)

router = APIRouter(prefix="/api", tags=["proactive"])


class FeedbackRequest(BaseModel):
    action: Literal["got_it", "snooze", "not_useful"]


class ProjectModeRequest(BaseModel):
    project: str
    top_k: int = 5


class PushSubscriptionRequest(BaseModel):
    endpoint: str
    keys: Dict[str, str]


class PushUnsubscribeRequest(BaseModel):
    endpoint: str


@router.get("/proactive/resurface")
def get_resurface(limit: int = Query(default=3, ge=1, le=10)):
    return {"cards": get_resurface_feed(limit=limit)}


@router.post("/proactive/resurface/{row_id}/feedback")
def post_resurface_feedback(row_id: int, payload: FeedbackRequest):
    updated = record_resurface_feedback(row_id, payload.action)
    if not updated:
        raise HTTPException(status_code=404, detail="Saved item not found.")
    return updated


@router.post("/proactive/project")
async def post_project_mode(payload: ProjectModeRequest):
    if not payload.project.strip():
        raise HTTPException(status_code=400, detail="Please describe what you are working on.")
    try:
        return await run_in_threadpool(run_project_mode, payload.project, payload.top_k)
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/proactive/digest")
def get_digest():
    return {"digest": get_latest_digest()}


@router.post("/proactive/digest/generate")
async def generate_digest_now():
    try:
        digest = await run_in_threadpool(generate_weekly_digest, 7)
        return {"digest": digest}
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/cron/proactive")
async def vercel_cron_proactive(authorization: str = Header(default="")):
    """Daily Vercel Cron endpoint: schedules uninitialized items and creates a weekly digest every 7 days."""
    if settings.cron_secret:
        expected = f"Bearer {settings.cron_secret}"
        if not secrets.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="Invalid cron authorization.")

    now_dt = datetime.now(timezone.utc)
    backfilled = await run_in_threadpool(backfill_missing_resurface_dates, now_dt.isoformat())

    latest = await run_in_threadpool(get_latest_digest)
    digest_generated = False
    should_generate = latest is None
    if latest and latest.get("created_at"):
        try:
            last_dt = datetime.fromisoformat(latest["created_at"])
            if now_dt - last_dt >= timedelta(days=7):
                should_generate = True
        except ValueError:
            should_generate = True

    if should_generate:
        try:
            await run_in_threadpool(generate_weekly_digest, 7)
            digest_generated = True
        except RuntimeError:
            digest_generated = False

    push_sent = 0
    if settings.vapid_private_key and settings.vapid_public_key:
        due_cards = await run_in_threadpool(get_resurface_feed, 3)
        if due_cards:
            subs = await run_in_threadpool(list_push_subscriptions)
            payload_str = json.dumps(
                {
                    "title": "Second Brain",
                    "body": f"{len(due_cards)} saved idea(s) ready to resurface: {due_cards[0]['title']}",
                    "url": "/",
                }
            )
            for sub in subs:
                try:
                    webpush(
                        subscription_info={
                            "endpoint": sub["endpoint"],
                            "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
                        },
                        data=payload_str,
                        vapid_private_key=settings.vapid_private_key,
                        vapid_claims={"sub": settings.vapid_claims_sub},
                    )
                    push_sent += 1
                except WebPushException as exc:
                    if exc.response is not None and exc.response.status_code in (404, 410):
                        delete_push_subscription(sub["endpoint"])

    return {
        "ok": True,
        "backfilled_resurface": backfilled,
        "digest_generated": digest_generated,
        "push_sent": push_sent,
    }


@router.get("/push/vapid-public-key")
def get_vapid_public_key():
    return {
        "public_key": settings.vapid_public_key,
        "configured": bool(settings.vapid_public_key and settings.vapid_private_key),
    }


@router.post("/push/subscribe")
def subscribe_push(payload: PushSubscriptionRequest):
    p256dh = payload.keys.get("p256dh", "")
    auth = payload.keys.get("auth", "")
    if not payload.endpoint or not p256dh or not auth:
        raise HTTPException(status_code=400, detail="Invalid push subscription payload.")
    save_push_subscription(payload.endpoint, p256dh, auth)
    return {"subscribed": True}


@router.post("/push/unsubscribe")
def unsubscribe_push(payload: PushUnsubscribeRequest):
    delete_push_subscription(payload.endpoint)
    return {"subscribed": False}
