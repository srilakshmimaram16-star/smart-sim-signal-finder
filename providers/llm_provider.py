"""Configurable backend-only LLM provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import requests


class LLMError(Exception):
    """Raised when the configured LLM provider fails or is unavailable."""


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, system_prompt: str, user_message: str) -> str:
        pass

    @abstractmethod
    def status(self) -> dict[str, Any]:
        pass


class DisabledLLMProvider(LLMProvider):
    name = "none"

    def generate(self, system_prompt: str, user_message: str) -> str:
        raise LLMError("No LLM provider configured; using local FAQ fallback.")

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": False,
            "fallback": "multilingual_local_faq",
        }


class GeminiLLMProvider(LLMProvider):
    """Calls Google Gemini REST API from the backend only."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.0-flash", timeout_s: float = 15.0):
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-2.0-flash"
        self.timeout_s = timeout_s

    def generate(self, system_prompt: str, user_message: str) -> str:
        if not self.api_key:
            raise LLMError("LLM_API_KEY is missing for Gemini provider.")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_message}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 700},
        }
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise LLMError(f"Gemini API request failed ({exc.__class__.__name__}).") from exc

        if resp.status_code != 200:
            raise LLMError(f"Gemini API returned HTTP {resp.status_code}.")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError("Gemini returned no candidates.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not text:
            raise LLMError("Gemini returned an empty response.")
        return text

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": bool(self.api_key),
            "model": self.model,
        }


class OpenAICompatibleLLMProvider(LLMProvider):
    """Works with OpenAI, Groq, OpenRouter, Ollama, or any /chat/completions API."""

    name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_s: float = 15.0,
    ):
        self.api_key = api_key.strip()
        self.model = model.strip() or "gpt-4o-mini"
        self.base_url = (base_url.strip() or "https://api.openai.com/v1").rstrip("/")
        self.timeout_s = timeout_s

    def generate(self, system_prompt: str, user_message: str) -> str:
        if not self.api_key and "localhost" not in self.base_url and "127.0.0.1" not in self.base_url:
            raise LLMError("LLM_API_KEY is missing for OpenAI-compatible provider.")
        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": 700,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        }
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise LLMError(f"LLM API request failed ({exc.__class__.__name__}).") from exc

        if resp.status_code != 200:
            raise LLMError(f"LLM API returned HTTP {resp.status_code}.")

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("LLM returned no choices.")
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise LLMError("LLM returned an empty response.")
        return content

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": bool(self.api_key) or "localhost" in self.base_url or "127.0.0.1" in self.base_url,
            "model": self.model,
            "base_url": self.base_url,
        }


def build_llm_provider(app_config) -> LLMProvider:
    mode = str(app_config.get("LLM_PROVIDER", "none")).lower()
    api_key = app_config.get("LLM_API_KEY", "")
    model = app_config.get("LLM_MODEL", "")
    base_url = app_config.get("LLM_BASE_URL", "")
    timeout_s = float(app_config.get("REQUEST_TIMEOUT_S", 15.0))

    if mode == "gemini":
        return GeminiLLMProvider(api_key=api_key, model=model or "gemini-2.0-flash", timeout_s=timeout_s)
    if mode in {"openai", "openai_compatible"}:
        return OpenAICompatibleLLMProvider(
            api_key=api_key,
            model=model or "gpt-4o-mini",
            base_url=base_url or "https://api.openai.com/v1",
            timeout_s=timeout_s,
        )
    return DisabledLLMProvider()
