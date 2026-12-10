"""Hosted language model clients.

Gemini 2.5 Pro runs the text and figure passes and GPT-4o runs the source check. Generation
settings are left at the provider defaults, so no temperature, sampling or output length is
set here.
"""

import base64
import json
import mimetypes
import re
from pathlib import Path
from typing import Protocol

from common.config import secret
from common.services import call_model

FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


class ModelClient(Protocol):
    """A model that returns text for a prompt and an optional image."""

    def generate(self, prompt: str, image: Path | None = None) -> str: ...


class GeminiClient:
    """Google Gemini through the google-genai SDK."""

    def __init__(self, model: str, setting: str):
        from google import genai

        self.model, self.setting = model, setting
        self.client = genai.Client(api_key=secret("GEMINI_API_KEY"))

    def generate(self, prompt: str, image: Path | None = None) -> str:
        from google.genai import types

        contents: list = [prompt]
        if image is not None:
            mime = mimetypes.guess_type(image.name)[0] or "image/jpeg"
            contents.append(types.Part.from_bytes(data=image.read_bytes(), mime_type=mime))
        response = call_model(
            lambda: self.client.models.generate_content(model=self.model, contents=contents),
            self.model, self.setting)
        return response.text or ""


class OpenAIClient:
    """OpenAI chat models through the openai SDK. Retries are handled by call_model."""

    def __init__(self, model: str, setting: str):
        from openai import OpenAI

        self.model, self.setting = model, setting
        self.client = OpenAI(api_key=secret("OPENAI_API_KEY"), max_retries=0)

    def generate(self, prompt: str, image: Path | None = None) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        if image is not None:
            mime = mimetypes.guess_type(image.name)[0] or "image/jpeg"
            data = base64.b64encode(image.read_bytes()).decode("ascii")
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{data}"}})
        response = call_model(lambda: self.client.chat.completions.create(
            model=self.model, messages=[{"role": "user", "content": content}]), self.model, self.setting)
        return response.choices[0].message.content or ""


def make_client(model: str, setting: str) -> ModelClient:
    """Return the client for a model named by a setting of config/pipeline.yaml."""
    if model.startswith("gemini"):
        return GeminiClient(model, setting)
    if model.startswith(("gpt", "o1", "o3", "o4")):
        return OpenAIClient(model, setting)
    raise ValueError(f"No client for model {model!r} ({setting})")


def parse_json(text: str):
    """Parse a model reply as JSON.

    The prompts ask for bare JSON. A reply wrapped in a markdown fence or surrounded by a
    sentence is still accepted when exactly one JSON value can be cut out of it.
    """
    text = text.strip()
    fenced = FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
        if not starts:
            raise
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[start:end + 1])
