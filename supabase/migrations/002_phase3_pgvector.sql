-- Phase 3 Migration: Enable pgvector for Supabase RAG & related-item similarity
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE videos
  ADD COLUMN IF NOT EXISTS embedding_vec vector(3072);

CREATE OR REPLACE FUNCTION match_videos(
  query_embedding vector(3072),
  match_count int DEFAULT 6
)
RETURNS TABLE (
  id int,
  title text,
  platform text,
  original_url text,
  short_summary text,
  searchable_text text,
  similarity float
)
LANGUAGE sql STABLE AS $$
  SELECT
    v.id,
    v.title,
    v.platform,
    v.original_url,
    v.short_summary,
    v.searchable_text,
    1 - (v.embedding_vec <=> query_embedding) AS similarity
  FROM videos v
  WHERE v.embedding_vec IS NOT NULL
  ORDER BY v.embedding_vec <=> query_embedding
  LIMIT match_count;
$$;
