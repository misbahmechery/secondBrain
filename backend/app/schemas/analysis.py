from typing import List, Optional
from pydantic import BaseModel, Field


class TimestampEvent(BaseModel):
    timestamp: str = Field(
        description="Timestamp in MM:SS format where the event or idea occurs."
    )
    description: str = Field(
        description="Concise note of what happens or is explained at this timestamp."
    )


class VisualObservation(BaseModel):
    timestamp: Optional[str] = Field(
        default=None,
        description="Optional MM:SS timestamp where this is visible.",
    )
    observed_fact: str = Field(
        description="Strictly what is directly visible on screen without guessing."
    )
    interpretation: Optional[str] = Field(
        default=None,
        description="Reasonable interpretation of function or meaning, clearly separated from fact.",
    )
    uncertainty_note: Optional[str] = Field(
        default=None,
        description="What cannot be determined from the video alone (e.g., hidden parts, exact materials).",
    )


class GeminiVideoAnalysis(BaseModel):
    """Structured analysis returned by Gemini."""

    inferred_title: str = Field(
        description="Concise title if the original title is not provided."
    )
    short_summary: str = Field(
        description="Concise 2-4 sentence summary of the video. Useful notes, not a long essay."
    )
    main_ideas: List[str] = Field(
        default_factory=list,
        description="3-6 key ideas or takeaways from the video.",
    )
    important_concepts: List[str] = Field(
        default_factory=list,
        description="Important concepts, techniques, or topics covered.",
    )
    visual_description: str = Field(
        description="Concise description of what is visually shown, including silent demonstrations, objects, and visual progression."
    )
    visual_observations: List[VisualObservation] = Field(
        default_factory=list,
        description="Key visual observations separating directly observed facts from interpretations.",
    )
    design_or_engineering_insights: List[str] = Field(
        default_factory=list,
        description="Design, product, furniture, or engineering insights when relevant; empty list if not applicable.",
    )
    useful_timestamps: List[TimestampEvent] = Field(
        default_factory=list,
        description="Useful MM:SS timestamps for revisiting key moments.",
    )
    searchable_tags: List[str] = Field(
        default_factory=list,
        description="5-10 concise searchable tags and descriptive visual keywords.",
    )


class VideoAnalysisResult(BaseModel):
    """Full API response combining YouTube metadata and Gemini analysis."""

    video_id: Optional[str] = None
    platform: str = "youtube"
    original_url: Optional[str] = None
    title: str
    channel_name: Optional[str] = None
    thumbnail_url: Optional[str] = None
    analysis_source: str = Field(
        description="'youtube_url' for native Gemini URL input, 'meta_ai_import' for pasted Meta AI analysis, or 'manual_upload' for uploaded file fallback."
    )
    raw_imported_text: Optional[str] = Field(
        default=None,
        description="Original pasted AI analysis text when imported via Meta AI.",
    )
    short_summary: str
    main_ideas: List[str] = Field(default_factory=list)
    important_concepts: List[str] = Field(default_factory=list)
    visual_description: str
    visual_observations: List[VisualObservation] = Field(default_factory=list)
    design_or_engineering_insights: List[str] = Field(default_factory=list)
    useful_timestamps: List[TimestampEvent] = Field(default_factory=list)
    searchable_tags: List[str] = Field(default_factory=list)
