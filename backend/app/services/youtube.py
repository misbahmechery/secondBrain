import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx


class YouTubeValidationError(Exception):
    pass


YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass
class YouTubeMetadata:
    video_id: str
    canonical_url: str
    title: Optional[str]
    channel_name: Optional[str]
    thumbnail_url: str


def extract_youtube_video_id(url: str) -> str:
    """Validate a YouTube URL and extract its 11-character video ID."""
    cleaned = url.strip()
    if not cleaned:
        raise YouTubeValidationError("Please enter a YouTube URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise YouTubeValidationError("Please enter a valid http:// or https:// YouTube URL.")

    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    video_id: Optional[str] = None

    if host == "youtu.be":
        path_part = parsed.path.strip("/").split("/")[0]
        video_id = path_part or None
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/", "/v/")):
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2:
                video_id = parts[1]
    else:
        raise YouTubeValidationError(
            "Only YouTube URLs are supported (youtube.com/watch?v=..., youtu.be/..., or youtube.com/shorts/...)."
        )

    if not video_id or not YOUTUBE_ID_RE.match(video_id):
        raise YouTubeValidationError(
            "Could not find a valid 11-character YouTube video ID in that URL."
        )

    return video_id


def fetch_youtube_metadata(url: str) -> YouTubeMetadata:
    """Extract video ID and fetch public title, channel name, and thumbnail via YouTube oEmbed."""
    video_id = extract_youtube_video_id(url)
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    fallback_thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

    title: Optional[str] = None
    channel_name: Optional[str] = None
    thumbnail_url = fallback_thumb

    try:
        oembed_url = "https://www.youtube.com/oembed"
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(oembed_url, params={"url": canonical_url, "format": "json"})
            if resp.status_code == 200:
                data = resp.json()
                title = data.get("title") or None
                channel_name = data.get("author_name") or None
                thumbnail_url = data.get("thumbnail_url") or fallback_thumb
    except Exception:
        # Non-fatal: Gemini can still analyze the public URL if oEmbed is unreachable.
        pass

    return YouTubeMetadata(
        video_id=video_id,
        canonical_url=canonical_url,
        title=title,
        channel_name=channel_name,
        thumbnail_url=thumbnail_url,
    )
