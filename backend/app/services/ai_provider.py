from typing import List, Protocol

import httpx
from google import genai
from google.genai import types

from app.config import settings


class AIProvider(Protocol):
    """Provider interface so Gemini stays default on Vercel while Ollama can be plugged in locally."""

    def generate_text(self, prompt: str, system_instruction: str = "") -> str:
        ...

    def embed_text(self, text: str) -> List[float]:
        ...


class GeminiProvider:
    def _client(self) -> genai.Client:
        if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        return genai.Client(api_key=settings.gemini_api_key)

    def generate_text(self, prompt: str, system_instruction: str = "") -> str:
        client = self._client()
        cfg = types.GenerateContentConfig(temperature=0.2)
        if system_instruction:
            cfg.system_instruction = system_instruction
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=cfg,
        )
        return resp.text or ""

    def embed_text(self, text: str) -> List[float]:
        client = self._client()
        res = client.models.embed_content(
            model=settings.embedding_model,
            contents=text,
        )
        return list(res.embeddings[0].values)


class OllamaProvider:
    """Optional local LLM provider for offline/private use on macOS (e.g., 32GB M1 Pro)."""

    def generate_text(self, prompt: str, system_instruction: str = "") -> str:
        full_prompt = f"{system_instruction}\n\n{prompt}" if system_instruction else prompt
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/generate",
                json={"model": settings.ollama_model, "prompt": full_prompt, "stream": False},
            )
            resp.raise_for_status()
            return resp.json().get("response", "")

    def embed_text(self, text: str) -> List[float]:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/embeddings",
                json={"model": settings.ollama_model, "prompt": text},
            )
            resp.raise_for_status()
            return list(resp.json().get("embedding", []))


def get_ai_provider() -> AIProvider:
    if settings.ai_provider.strip().lower() == "ollama":
        return OllamaProvider()
    return GeminiProvider()
