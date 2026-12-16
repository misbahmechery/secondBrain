import time
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import settings
from app.schemas.analysis import GeminiVideoAnalysis, VideoAnalysisResult
from app.services.youtube import YouTubeMetadata


class GeminiConfigError(Exception):
    pass


class GeminiQuotaError(Exception):
    pass


class YouTubeInaccessibleError(Exception):
    pass


class GeminiAnalysisError(Exception):
    pass


SYSTEM_INSTRUCTION = """You are an AI assistant for a personal YouTube Second Brain knowledge library.
Your job is to produce concise, high-signal notes—never a long essay.

CORE PRINCIPLES:
1. AUDIO + VISUAL UNDERSTANDING: Understand both spoken audio and what is visually demonstrated. Do not rely only on transcripts—many videos are silent demonstrations, product designs, furniture, mechanisms, or visual processes.
2. SEPARATE FACTS FROM INTERPRETATIONS:
   - Observed fact: Only what is directly visible or heard.
   - Interpretation: Reasonable explanation of what a feature or step does.
   - Uncertainty note: Explicitly state what cannot be determined from the video (do not invent hidden mechanisms, exact dimensions, or unverified materials).
3. CONCISE & SEARCHABLE: Extract clear main ideas, important concepts, useful MM:SS timestamps, and descriptive tags/keywords (including visual descriptions someone might search weeks later without remembering the title).
4. DESIGN & ENGINEERING INSIGHTS: Include them when relevant to the video; otherwise leave design_or_engineering_insights as an empty list [].
"""

ANALYSIS_PROMPT = """Analyze this video and return concise, structured notes in JSON.
Focus on what someone saving this to their personal knowledge library will want to rediscover later."""


def _get_client() -> genai.Client:
    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        raise GeminiConfigError(
            "GEMINI_API_KEY is not configured. Copy backend/.env.example to backend/.env and add your key."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def _handle_api_error(exc: genai_errors.APIError, is_youtube: bool = False) -> None:
    status_code = getattr(exc, "code", None)
    msg = str(exc)
    lowered = msg.lower()

    if status_code == 429:
        raise GeminiQuotaError(
            "Gemini API rate limit or quota exceeded (HTTP 429). Wait a moment and try again."
        ) from exc
    if status_code in (401, 403) and "api key" in lowered:
        raise GeminiConfigError(
            "Gemini API authentication failed. Check that GEMINI_API_KEY in backend/.env is valid."
        ) from exc
    if is_youtube and (
        status_code in (400, 403, 404)
        or any(
            k in lowered
            for k in (
                "unable to process",
                "cannot access",
                "inaccessible",
                "private",
                "unavailable",
                "permission",
                "not found",
                "unsupported",
            )
        )
    ):
        raise YouTubeInaccessibleError(
            "Gemini could not access this YouTube URL directly (it may be private, deleted, "
            "age-restricted, region-locked, or unsupported for direct URL input). "
            "If you have a local copy of the video, you can use the Manual Video Upload fallback."
        ) from exc
    raise GeminiAnalysisError(f"Gemini API error: {msg}") from exc


def _build_result(
    parsed: GeminiVideoAnalysis,
    analysis_source: str,
    meta: Optional[YouTubeMetadata] = None,
) -> VideoAnalysisResult:
    return VideoAnalysisResult(
        video_id=meta.video_id if meta else None,
        platform="youtube" if meta else "upload",
        original_url=meta.canonical_url if meta else None,
        title=(meta.title if meta and meta.title else parsed.inferred_title),
        channel_name=meta.channel_name if meta else None,
        thumbnail_url=meta.thumbnail_url if meta else None,
        analysis_source=analysis_source,
        short_summary=parsed.short_summary,
        main_ideas=parsed.main_ideas,
        important_concepts=parsed.important_concepts,
        visual_description=parsed.visual_description,
        visual_observations=parsed.visual_observations,
        design_or_engineering_insights=parsed.design_or_engineering_insights,
        useful_timestamps=parsed.useful_timestamps,
        searchable_tags=parsed.searchable_tags,
    )


def analyze_youtube_url(meta: YouTubeMetadata) -> VideoAnalysisResult:
    """Send a public YouTube URL directly to Gemini using native Part.from_uri."""
    client = _get_client()

    prompt = ANALYSIS_PROMPT
    if meta.title:
        prompt = f"{ANALYSIS_PROMPT}\nVideo title: '{meta.title}' by '{meta.channel_name or 'Unknown'}'."

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_uri(
                    file_uri=meta.canonical_url,
                    mime_type="video/mp4",
                ),
                prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )

        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")

        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return _build_result(parsed, analysis_source="youtube_url", meta=meta)

    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=True)


def _wait_for_file_active(client: genai.Client, file_name: str, timeout_seconds: int = 180):
    deadline = time.time() + timeout_seconds
    current = client.files.get(name=file_name)
    while getattr(current.state, "name", None) == "PROCESSING":
        if time.time() > deadline:
            raise GeminiAnalysisError(
                f"Timed out waiting for Gemini to process uploaded video ({timeout_seconds}s)."
            )
        time.sleep(2)
        current = client.files.get(name=file_name)

    if getattr(current.state, "name", None) == "FAILED":
        raise GeminiAnalysisError("Gemini File API failed to process the uploaded video.")
    return current


def analyze_video_file(video_path: Path) -> VideoAnalysisResult:
    """Manual fallback: upload a local video file to Gemini File API and clean up afterwards."""
    client = _get_client()
    uploaded_file = None

    try:
        uploaded_file = client.files.upload(file=str(video_path))
        active_file = _wait_for_file_active(client, uploaded_file.name)

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[active_file, ANALYSIS_PROMPT],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )

        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")

        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return _build_result(parsed, analysis_source="manual_upload")

    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)


def analyze_quick_note(raw_text: str, title_hint: Optional[str] = None) -> VideoAnalysisResult:
    """Structure and auto-tag a quick personal note into the Second Brain schema."""
    client = _get_client()
    prompt = (
        f"{ANALYSIS_PROMPT}\n\n"
        "The source below is a quick personal note or idea captured by the user. "
        "Organize it into a concise title, short_summary, main_ideas, important_concepts, "
        "design_or_engineering_insights (if relevant), and searchable_tags. "
        "Leave visual_observations and useful_timestamps as [] if not applicable.\n\n"
        f"--- NOTE ---\n{raw_text.strip()}"
    )
    if title_hint:
        prompt += f"\nTitle hint: '{title_hint}'."

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )
        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")
        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return VideoAnalysisResult(
            video_id=None,
            platform="note",
            original_url=None,
            title=title_hint.strip() if title_hint and title_hint.strip() else parsed.inferred_title,
            channel_name="Personal Note",
            thumbnail_url=None,
            analysis_source="quick_note",
            raw_imported_text=raw_text.strip(),
            short_summary=parsed.short_summary,
            main_ideas=parsed.main_ideas,
            important_concepts=parsed.important_concepts,
            visual_description=parsed.visual_description or "Text note.",
            visual_observations=parsed.visual_observations,
            design_or_engineering_insights=parsed.design_or_engineering_insights,
            useful_timestamps=parsed.useful_timestamps,
            searchable_tags=parsed.searchable_tags,
        )
    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)


def analyze_voice_note(audio_bytes: bytes, mime_type: str = "audio/webm") -> VideoAnalysisResult:
    """Transcribe and analyze a voice note directly with Gemini."""
    client = _get_client()
    prompt = (
        f"{ANALYSIS_PROMPT}\n\n"
        "The source is a recorded voice note. Transcribe the key thoughts accurately into "
        "short_summary and main_ideas, extract important_concepts and searchable_tags, "
        "and include the full transcription in visual_description (prefixed with 'Transcript: '). "
        "Leave visual_observations and useful_timestamps as [] unless specific moments apply."
    )

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )
        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")
        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return VideoAnalysisResult(
            video_id=None,
            platform="voice",
            original_url=None,
            title=parsed.inferred_title,
            channel_name="Voice Note",
            thumbnail_url=None,
            analysis_source="voice_note",
            short_summary=parsed.short_summary,
            main_ideas=parsed.main_ideas,
            important_concepts=parsed.important_concepts,
            visual_description=parsed.visual_description,
            visual_observations=parsed.visual_observations,
            design_or_engineering_insights=parsed.design_or_engineering_insights,
            useful_timestamps=parsed.useful_timestamps,
            searchable_tags=parsed.searchable_tags,
        )
    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)
    finally:
        if uploaded_file is not None and getattr(uploaded_file, "name", None):
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass


def analyze_meta_ai_text(
    raw_text: str,
    video_id: str,
    canonical_url: str,
    author_hint: Optional[str] = None,
) -> VideoAnalysisResult:
    """Use Gemini to structure a pasted Meta AI Instagram analysis into the exact same schema as YouTube."""
    client = _get_client()

    prompt = (
        f"{ANALYSIS_PROMPT}\n\n"
        "The source below is a Meta AI analysis of an Instagram Reel. "
        "Structure it into the exact same JSON format (short_summary, main_ideas, important_concepts, "
        "visual_description, visual_observations separating observed facts from interpretations, "
        "design_or_engineering_insights when relevant, useful_timestamps, and searchable_tags). "
        "Do NOT invent details or timestamps that are not supported by the text.\n\n"
        f"--- META AI ANALYSIS ---\n{raw_text.strip()}"
    )

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )

        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")

        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return VideoAnalysisResult(
            video_id=video_id,
            platform="instagram",
            original_url=canonical_url,
            title=parsed.inferred_title,
            channel_name=author_hint,
            thumbnail_url=None,
            analysis_source="meta_ai_gemini",
            raw_imported_text=raw_text.strip(),
            short_summary=parsed.short_summary,
            main_ideas=parsed.main_ideas,
            important_concepts=parsed.important_concepts,
            visual_description=parsed.visual_description,
            visual_observations=parsed.visual_observations,
            design_or_engineering_insights=parsed.design_or_engineering_insights,
            useful_timestamps=parsed.useful_timestamps,
            searchable_tags=parsed.searchable_tags,
        )
    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)


def analyze_quick_note(raw_text: str, title_hint: Optional[str] = None) -> VideoAnalysisResult:
    """Structure and auto-tag a quick personal note into the Second Brain schema."""
    client = _get_client()
    prompt = (
        f"{ANALYSIS_PROMPT}\n\n"
        "The source below is a quick personal note or idea captured by the user. "
        "Organize it into a concise title, short_summary, main_ideas, important_concepts, "
        "design_or_engineering_insights (if relevant), and searchable_tags. "
        "Leave visual_observations and useful_timestamps as [] if not applicable.\n\n"
        f"--- NOTE ---\n{raw_text.strip()}"
    )
    if title_hint:
        prompt += f"\nTitle hint: '{title_hint}'."

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )
        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")
        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return VideoAnalysisResult(
            video_id=None,
            platform="note",
            original_url=None,
            title=title_hint.strip() if title_hint and title_hint.strip() else parsed.inferred_title,
            channel_name="Personal Note",
            thumbnail_url=None,
            analysis_source="quick_note",
            raw_imported_text=raw_text.strip(),
            short_summary=parsed.short_summary,
            main_ideas=parsed.main_ideas,
            important_concepts=parsed.important_concepts,
            visual_description=parsed.visual_description or "Text note.",
            visual_observations=parsed.visual_observations,
            design_or_engineering_insights=parsed.design_or_engineering_insights,
            useful_timestamps=parsed.useful_timestamps,
            searchable_tags=parsed.searchable_tags,
        )
    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)


def analyze_voice_note(audio_bytes: bytes, mime_type: str = "audio/webm") -> VideoAnalysisResult:
    """Transcribe and analyze a voice note directly with Gemini."""
    client = _get_client()
    prompt = (
        f"{ANALYSIS_PROMPT}\n\n"
        "The source is a recorded voice note. Transcribe the key thoughts accurately into "
        "short_summary and main_ideas, extract important_concepts and searchable_tags, "
        "and include the full transcription in visual_description (prefixed with 'Transcript: '). "
        "Leave visual_observations and useful_timestamps as [] unless specific moments apply."
    )

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiVideoAnalysis,
                temperature=0.2,
            ),
        )
        if not response.text:
            raise GeminiAnalysisError("Gemini returned an empty response.")
        parsed = GeminiVideoAnalysis.model_validate_json(response.text)
        return VideoAnalysisResult(
            video_id=None,
            platform="voice",
            original_url=None,
            title=parsed.inferred_title,
            channel_name="Voice Note",
            thumbnail_url=None,
            analysis_source="voice_note",
            short_summary=parsed.short_summary,
            main_ideas=parsed.main_ideas,
            important_concepts=parsed.important_concepts,
            visual_description=parsed.visual_description,
            visual_observations=parsed.visual_observations,
            design_or_engineering_insights=parsed.design_or_engineering_insights,
            useful_timestamps=parsed.useful_timestamps,
            searchable_tags=parsed.searchable_tags,
        )
    except genai_errors.APIError as exc:
        _handle_api_error(exc, is_youtube=False)
