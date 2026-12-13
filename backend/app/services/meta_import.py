import re
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from app.schemas.analysis import TimestampEvent, VideoAnalysisResult, VisualObservation


class MissingInstagramUrlError(Exception):
    pass


class InvalidInstagramUrlError(Exception):
    pass


class EmptyImportTextError(Exception):
    pass


INSTAGRAM_URL_IN_TEXT_RE = re.compile(
    r"https?://(?:www\.|m\.)?instagram\.com/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)[^\s)>\]]*",
    re.IGNORECASE,
)
INSTAGRAM_PATH_RE = re.compile(r"^/(reel|reels|p|tv)/([A-Za-z0-9_-]+)/?")
TIMESTAMP_LINE_RE = re.compile(
    r"^(?:[-*•]\s*)?(?:\*\*|\[)?(\d{1,2}:\d{2}(?::\d{2})?)(?:\*\*|\])?\s*[-–—:]?\s*(.+)$"
)

SECTION_ALIASES: Dict[str, str] = {
    "title": "title",
    "video title": "title",
    "creator": "creator",
    "author": "creator",
    "account": "creator",
    "channel": "creator",
    "url": "url",
    "instagram url": "url",
    "original url": "url",
    "source": "url",
    "link": "url",
    "summary": "summary",
    "video summary": "summary",
    "short summary": "summary",
    "overview": "summary",
    "detailed explanation": "explanation",
    "explanation": "explanation",
    "visual observations": "visual",
    "visual description": "visual",
    "visuals": "visual",
    "visual": "visual",
    "what's shown": "visual",
    "important ideas": "ideas",
    "main ideas": "ideas",
    "key ideas": "ideas",
    "key takeaways": "ideas",
    "takeaways": "ideas",
    "insights": "ideas",
    "concepts": "concepts",
    "important concepts": "concepts",
    "topics": "concepts",
    "timestamps": "timestamps",
    "key moments": "timestamps",
    "timeline": "timestamps",
    "tags": "tags",
    "keywords": "tags",
    "hashtags": "tags",
}


def validate_instagram_url(url: str) -> Tuple[str, str]:
    """Validate an Instagram Reel/post URL and return (shortcode, canonical_url)."""
    cleaned = url.strip().rstrip(".,;)")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise InvalidInstagramUrlError("Please enter a valid http:// or https:// Instagram URL.")

    host = (parsed.hostname or "").lower()
    if not (host == "instagram.com" or host.endswith(".instagram.com")):
        raise InvalidInstagramUrlError("The URL must be an instagram.com Reel or video post link.")

    match = INSTAGRAM_PATH_RE.match(parsed.path)
    if not match:
        raise InvalidInstagramUrlError(
            "Unsupported Instagram URL format. Expected /reel/..., /p/..., or /tv/..."
        )

    kind, shortcode = match.group(1).lower(), match.group(2)
    canonical_kind = "reel" if kind in ("reel", "reels") else kind
    canonical_url = f"https://www.instagram.com/{canonical_kind}/{shortcode}/"
    return shortcode, canonical_url


def extract_instagram_url_from_text(raw_text: str) -> Optional[str]:
    match = INSTAGRAM_URL_IN_TEXT_RE.search(raw_text)
    if not match:
        return None
    return match.group(0).rstrip(".,;)")


def _normalize_heading(line: str) -> Optional[Tuple[str, str]]:
    """
    Detect if a line is a section heading like 'Summary:', '**Visual Observations:**', or '### Tags'.
    Returns (canonical_section_name, inline_remainder) or None.
    """
    stripped = line.strip()
    if not stripped:
        return None

    # Strip markdown heading hashes and surrounding bold markers
    cleaned = re.sub(r"^#{1,6}\s*", "", stripped)
    cleaned = cleaned.replace("**", "").strip()

    if ":" in cleaned:
        left, right = cleaned.split(":", 1)
        key = left.strip().lower()
        if key in SECTION_ALIASES:
            return SECTION_ALIASES[key], right.strip()

    key_only = cleaned.rstrip(":").strip().lower()
    if key_only in SECTION_ALIASES:
        return SECTION_ALIASES[key_only], ""

    return None


def _strip_bullet(line: str) -> str:
    return re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line.strip()).strip()


def _parse_tags(lines: List[str]) -> List[str]:
    tags: List[str] = []
    seen = set()
    for line in lines:
        cleaned = _strip_bullet(line)
        # Split by commas or whitespace if hashtags
        tokens = re.split(r"[,;\n]+", cleaned)
        for tok in tokens:
            tok = tok.strip()
            if not tok:
                continue
            if "#" in tok and " " in tok:
                for sub in tok.split():
                    t = sub.lstrip("#").strip(".,;:").lower()
                    if t and t not in seen:
                        seen.add(t)
                        tags.append(t)
            else:
                t = tok.lstrip("#").strip(".,;:").lower()
                if t and t not in seen:
                    seen.add(t)
                    tags.append(t)
    return tags


def parse_meta_ai_text(
    raw_text: str,
    override_url: Optional[str] = None,
) -> VideoAnalysisResult:
    """
    Parse a pasted Meta AI WhatsApp response into VideoAnalysisResult without calling Gemini
    and without inventing missing fields.
    """
    text = raw_text.strip()
    if not text:
        raise EmptyImportTextError("Please paste the Meta AI analysis text first.")

    candidate_url = (override_url or "").strip() or extract_instagram_url_from_text(text)
    if not candidate_url:
        raise MissingInstagramUrlError(
            "No Instagram URL was found in the pasted text. Please provide the Instagram Reel URL."
        )

    shortcode, canonical_url = validate_instagram_url(candidate_url)
    scoped_id = f"ig_{shortcode}"

    sections: Dict[str, List[str]] = {}
    current_section: Optional[str] = None
    unscoped_lines: List[str] = []

    for raw_line in text.splitlines():
        heading = _normalize_heading(raw_line)
        if heading:
            sec_name, remainder = heading
            current_section = sec_name
            sections.setdefault(sec_name, [])
            if remainder:
                sections[sec_name].append(remainder)
            continue

        stripped = raw_line.strip()
        if not stripped:
            continue

        if current_section is not None:
            sections[current_section].append(stripped)
        else:
            # Ignore standalone URL lines when collecting fallback summary/title lines
            if not INSTAGRAM_URL_IN_TEXT_RE.fullmatch(stripped):
                unscoped_lines.append(stripped)

    # Title
    title_lines = sections.get("title", [])
    if title_lines:
        title = _strip_bullet(title_lines[0]).replace("**", "").strip()
    elif unscoped_lines:
        first = _strip_bullet(unscoped_lines[0]).replace("**", "").strip()
        title = first[:117].rstrip() + "..." if len(first) > 120 else first
    else:
        title = f"Instagram Reel ({shortcode})"

    # Creator
    creator_lines = sections.get("creator", [])
    channel_name = _strip_bullet(creator_lines[0]).lstrip("@") if creator_lines else None

    # Summary & Explanation
    summary_lines = sections.get("summary", [])
    explanation_lines = sections.get("explanation", [])
    if summary_lines:
        short_summary = " ".join(_strip_bullet(l) for l in summary_lines)
    elif explanation_lines:
        short_summary = " ".join(_strip_bullet(l) for l in explanation_lines)
    elif unscoped_lines:
        short_summary = " ".join(unscoped_lines[:3])
    else:
        short_summary = "Imported Meta AI analysis (see original pasted text)."

    # Visual description & observations
    visual_lines = sections.get("visual", [])
    visual_observations: List[VisualObservation] = []
    for line in visual_lines:
        cleaned = _strip_bullet(line)
        if not cleaned:
            continue
        ts_match = TIMESTAMP_LINE_RE.match(cleaned)
        if ts_match:
            visual_observations.append(
                VisualObservation(
                    timestamp=ts_match.group(1),
                    observed_fact=ts_match.group(2).strip(),
                )
            )
        else:
            visual_observations.append(VisualObservation(observed_fact=cleaned))

    visual_description = (
        " ".join(_strip_bullet(l) for l in visual_lines)
        if visual_lines
        else "Not separately provided in pasted Meta AI response."
    )

    # Main ideas & concepts
    main_ideas = [_strip_bullet(l) for l in sections.get("ideas", []) if _strip_bullet(l)]
    important_concepts = _parse_tags(sections.get("concepts", [])) if sections.get("concepts") else []

    # Timestamps
    useful_timestamps: List[TimestampEvent] = []
    for line in sections.get("timestamps", []):
        cleaned = _strip_bullet(line)
        ts_match = TIMESTAMP_LINE_RE.match(cleaned)
        if ts_match:
            useful_timestamps.append(
                TimestampEvent(
                    timestamp=ts_match.group(1),
                    description=ts_match.group(2).strip(),
                )
            )

    # Tags
    searchable_tags = _parse_tags(sections.get("tags", [])) if sections.get("tags") else []

    return VideoAnalysisResult(
        video_id=scoped_id,
        platform="instagram",
        original_url=canonical_url,
        title=title,
        channel_name=channel_name,
        thumbnail_url=None,
        analysis_source="meta_ai_import",
        raw_imported_text=text,
        short_summary=short_summary,
        main_ideas=main_ideas,
        important_concepts=important_concepts,
        visual_description=visual_description,
        visual_observations=visual_observations,
        design_or_engineering_insights=[],
        useful_timestamps=useful_timestamps,
        searchable_tags=searchable_tags,
    )
