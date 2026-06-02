from __future__ import annotations

import json
import os
from typing import Any

import requests
from dotenv import load_dotenv

from src.output_schema import get_openrouter_response_format

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterClient:
    def __init__(
        self,
        api_key: str | None = None,
        timeout_seconds: int = 60,
    ) -> None:
        load_dotenv()
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY", "")
        self.timeout_seconds = timeout_seconds

    def _post_completion(self, payload: dict[str, Any]) -> requests.Response:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        return requests.post(
            url=OPENROUTER_URL,
            headers=headers,
            data=json.dumps(payload),
            timeout=self.timeout_seconds,
        )

    def complete_json(self, prompt: str, model_name: str) -> str:
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set. Create a local .env file first.")

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a precise systematic review screening assistant.",
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": get_openrouter_response_format(),
            "temperature": 0.1,
        }

        response = self._post_completion(payload)
        if response.status_code >= 400:
            payload["response_format"] = {"type": "json_object"}
            response = self._post_completion(payload)

        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
