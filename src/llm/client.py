from __future__ import annotations

import json
import logging
import os
from typing import Any

import requests

from src.config import Settings

logger = logging.getLogger(__name__)


def _responses_text(data: dict[str, Any]) -> str:
    """Extract output text from an OpenAI Responses API payload."""
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    parts = []
    for item in data.get("output") or []:
        for block in item.get("content") or []:
            if block.get("type") in ("output_text", "text"):
                parts.append(block.get("text", ""))
    if not parts:
        raise ValueError("Responses payload has no output text")
    return "".join(parts)


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def chat_text(self, *, system_prompt: str, user_prompt: str) -> str:
        """Request a Markdown response without JSON response constraints."""
        if not self.settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        base = self.settings.openai_base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key}"}
        if os.getenv("OPENAI_WIRE_API", "chat").lower() == "responses":
            response = requests.post(
                f"{base}/responses",
                headers=headers,
                json={
                    "model": self.settings.openai_model,
                    "instructions": system_prompt,
                    "input": user_prompt,
                    "stream": False,
                },
                timeout=self.settings.openai_timeout,
            )
            response.raise_for_status()
            return _responses_text(response.json())
        response = requests.post(
            f"{base}/chat/completions",
            headers=headers,
            json={
                "model": self.settings.openai_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
            },
            timeout=self.settings.openai_timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def chat_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if not self.settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        payload = {
            "model": self.settings.openai_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "response_format": {"type": "json_object"},
        }
        response = requests.post(
            f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": self.settings.base_url or "https://github.com",
                "X-Title": "Personal News Digest",
            },
            json=payload,
            timeout=self.settings.openai_timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            logger.error("LLM returned non-JSON content: %s", content[:500])
            raise
