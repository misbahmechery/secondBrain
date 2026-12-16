-- Phase 2 Migration: Spaced-repetition resurfacing & Weekly Digests
-- Safe to run multiple times (idempotent)

ALTER TABLE videos
  ADD COLUMN IF NOT EXISTS next_resurface_at TEXT,
  ADD COLUMN IF NOT EXISTS resurface_stage INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS resurface_status TEXT NOT NULL DEFAULT 'active',
  ADD COLUMN IF NOT EXISTS last_resurfaced_at TEXT;

-- Backfill existing rows so they enter the 1-day resurface queue
UPDATE videos
SET next_resurface_at = created_at
WHERE next_resurface_at IS NULL;

CREATE TABLE IF NOT EXISTS weekly_digests (
  id SERIAL PRIMARY KEY,
  week_start TEXT NOT NULL,
  week_end TEXT NOT NULL,
  item_count INTEGER NOT NULL,
  summary TEXT NOT NULL,
  connections_json TEXT NOT NULL,
  video_ids_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
