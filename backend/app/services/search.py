import math
from typing import Any, Dict, List, Optional, Tuple

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config import settings
from app.db.storage import load_all_for_search
from app.schemas.analysis import VideoAnalysisResult
from app.services.gemini_client import GeminiConfigError


class SearchMatch(BaseModel):
    id: int
    video_id: Optional[str] = None
    platform: str = "youtube"
    original_url: Optional[str] = None
    title: str
    channel_name: Optional[str] = None
    thumbnail_url: Optional[str] = None
    short_summary: str
    match_explanation: str
    relevant_timestamp: Optional[str] = None
    similarity_score: float


class _CandidateAssessment(BaseModel):
    id: int = Field(description="The saved video's numeric ID.")
    is_relevant: bool = Field(
        description="True only if this video genuinely answers or relates to the user's search query."
    )
    match_explanation: str = Field(
        description="Short 1-2 sentence explanation of why this video matches what the user is looking for."
    )
    relevant_timestamp: Optional[str] = Field(
        default=None,
        description="Most relevant MM:SS timestamp from the video's timestamps if applicable, else null.",
    )


class _RerankResponse(BaseModel):
    matches: List[_CandidateAssessment] = Field(default_factory=list)


def build_searchable_text(result: VideoAnalysisResult) -> str:
    parts = [
        f"Title: {result.title}",
        f"Channel: {result.channel_name or ''}",
        f"Summary: {result.short_summary}",
        f"Main ideas: {'; '.join(result.main_ideas)}",
        f"Concepts: {', '.join(result.important_concepts)}",
        f"Visual description: {result.visual_description}",
    ]
    if result.visual_observations:
        obs_text = "; ".join(
            f"[{o.timestamp or ''}] {o.observed_fact} ({o.interpretation or ''})"
            for o in result.visual_observations
        )
        parts.append(f"Visual observations: {obs_text}")
    if result.design_or_engineering_insights:
        parts.append(f"Insights: {'; '.join(result.design_or_engineering_insights)}")
    if result.useful_timestamps:
        ts_text = "; ".join(f"[{t.timestamp}] {t.description}" for t in result.useful_timestamps)
        parts.append(f"Timestamps: {ts_text}")
    if result.searchable_tags:
        parts.append(f"Tags: {', '.join(result.searchable_tags)}")
    if result.raw_imported_text:
        parts.append(f"Original notes: {result.raw_imported_text}")
    return "\n".join(parts)


def _get_client() -> genai.Client:
    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        raise GeminiConfigError(
            "GEMINI_API_KEY is not configured. Copy backend/.env.example to backend/.env and add your key."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def generate_embedding(text: str) -> List[float]:
    client = _get_client()
    res = client.models.embed_content(
        model=settings.embedding_model,
        contents=text,
    )
    return list(res.embeddings[0].values)


def cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def semantic_search(query: str, top_k: int = 5) -> List[SearchMatch]:
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    saved_items = load_all_for_search()
    if not saved_items:
        return []

    query_vec = generate_embedding(cleaned_query)

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in saved_items:
        score = cosine_similarity(query_vec, item["embedding"])
        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    # Pass a generous candidate pool (up to 15) so Gemini can evaluate long problem statements thoroughly
    candidates = scored[: max(top_k, 15)]

    # Build compact candidate context for Gemini relevance check + explanation
    candidate_blocks = []
    candidate_map: Dict[int, Tuple[float, Dict[str, Any]]] = {}
    for score, item in candidates:
        candidate_map[item["id"]] = (score, item)
        candidate_blocks.append(
            f"--- VIDEO ID {item['id']} (platform={item.get('platform', 'youtube')}, similarity={score:.3f}) ---\n"
            f"{item['searchable_text']}"
        )

    rerank_prompt = (
        "The user is searching their personal Second Brain library using a detailed description or problem statement.\n\n"
        f"USER PROBLEM STATEMENT / QUERY:\n\"\"\"\n{cleaned_query}\n\"\"\"\n\n"
        "Carefully read the user's problem statement and evaluate each candidate video below.\n"
        "- Mark is_relevant=true ONLY if the video genuinely helps solve, explain, or relate to the user's problem.\n"
        "- Write a clear 1-2 sentence match_explanation explaining HOW this video helps with their specific problem.\n"
        "- Include the most relevant MM:SS timestamp if one exists in the video's notes.\n"
        "- Do not include irrelevant videos just to fill results.\n\n"
        + "\n\n".join(candidate_blocks)
    )

    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=rerank_prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_RerankResponse,
                temperature=0.1,
            ),
        )
        if resp.text:
            reranked = _RerankResponse.model_validate_json(resp.text)
            results: List[SearchMatch] = []
            for m in reranked.matches:
                if not m.is_relevant or m.id not in candidate_map:
                    continue
                score, item = candidate_map[m.id]
                results.append(
                    SearchMatch(
                        id=item["id"],
                        video_id=item["video_id"],
                        platform=item.get("platform", "youtube"),
                        original_url=item["original_url"],
                        title=item["title"],
                        channel_name=item["channel_name"],
                        thumbnail_url=item["thumbnail_url"],
                        short_summary=item["short_summary"],
                        match_explanation=m.match_explanation,
                        relevant_timestamp=m.relevant_timestamp,
                        similarity_score=round(score, 3),
                    )
                )
            results.sort(key=lambda r: r.similarity_score, reverse=True)
            return results[:top_k]
    except Exception:
        pass

    # Fallback if rerank call fails: return high-similarity candidates directly
    fallback_results: List[SearchMatch] = []
    for score, item in candidates[:top_k]:
        if score < 0.45:
            continue
        fallback_results.append(
            SearchMatch(
                id=item["id"],
                video_id=item["video_id"],
                platform=item.get("platform", "youtube"),
                original_url=item["original_url"],
                title=item["title"],
                channel_name=item["channel_name"],
                thumbnail_url=item["thumbnail_url"],
                short_summary=item["short_summary"],
                match_explanation=item["short_summary"],
                relevant_timestamp=None,
                similarity_score=round(score, 3),
            )
        )
    return fallback_results


def get_related_items(row_id: int, top_k: int = 3, min_score: float = 0.50) -> List[Dict[str, Any]]:
    """Auto-link related items in the library based on embedding cosine similarity."""
    saved_items = load_all_for_search()
    target = next((item for item in saved_items if item["id"] == row_id), None)
    if not target or not target.get("embedding"):
        return []

    target_vec = target["embedding"]
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in saved_items:
        if item["id"] == row_id:
            continue
        score = cosine_similarity(target_vec, item.get("embedding") or [])
        if score >= min_score:
            scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "platform": item.get("platform", "youtube"),
            "channel_name": item.get("channel_name"),
            "original_url": item.get("original_url"),
            "similarity_score": round(score, 3),
        }
        for score, item in scored[:top_k]
    ]


class _ChatCitation(BaseModel):
    id: int = Field(description="Numeric ID of the cited saved item.")
    why_cited: str = Field(description="Brief note of what came from this source.")


class _ChatRAGOutput(BaseModel):
    answer: str = Field(description="Direct, grounded answer citing saved items by title.")
    citations: List[_ChatCitation] = Field(default_factory=list)


def chat_with_brain(question: str, top_k: int = 6) -> Dict[str, Any]:
    """RAG over saved items only, returning an answer with source citations."""
    cleaned = question.strip()
    if not cleaned:
        return {"answer": "", "citations": []}

    saved_items = load_all_for_search()
    if not saved_items:
        return {
            "answer": "Your Second Brain is empty. Save a few videos or notes first.",
            "citations": [],
        }

    query_vec = generate_embedding(cleaned)
    scored: List[Tuple[float, Dict[str, Any]]] = [
        (cosine_similarity(query_vec, item["embedding"]), item) for item in saved_items
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    candidates = scored[:top_k]

    candidate_map: Dict[int, Dict[str, Any]] = {}
    blocks = []
    for score, item in candidates:
        candidate_map[item["id"]] = item
        blocks.append(
            f"--- SOURCE ID {item['id']} | Title: {item['title']} | Platform: {item.get('platform', 'youtube')} (sim={score:.3f}) ---\n"
            f"{item['searchable_text']}"
        )

    prompt = (
        "Answer the user's question using ONLY the saved sources below.\n"
        "RULES:\n"
        "1. Never use outside knowledge or the open internet.\n"
        "2. Cite the source titles in your answer.\n"
        "3. If the saved sources do not contain enough information, state that clearly.\n\n"
        f"QUESTION: {cleaned}\n\n"
        + "\n\n".join(blocks)
    )

    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_ChatRAGOutput,
                temperature=0.2,
            ),
        )
        if not resp.text:
            return {"answer": "Could not generate an answer.", "citations": []}
        parsed = _ChatRAGOutput.model_validate_json(resp.text)
        citations = []
        for cit in parsed.citations:
            src = candidate_map.get(cit.id)
            if not src:
                continue
            citations.append(
                {
                    "id": src["id"],
                    "title": src["title"],
                    "platform": src.get("platform", "youtube"),
                    "original_url": src.get("original_url"),
                    "why_cited": cit.why_cited,
                }
            )
        return {"answer": parsed.answer, "citations": citations}
    except Exception as exc:
        raise RuntimeError(f"Chat request failed: {exc}") from exc
