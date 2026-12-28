"""NVIDIA NIM: one `nvapi-*` key, NVIDIA's hosted catalogue
(https://build.nvidia.com -> https://integrate.api.nvidia.com/v1). Any model
id NIM lists works, e.g. nim:meta/llama-3.2-90b-vision-instruct for vision or
nim:nvidia/llama-3.3-nemotron-super-49b-v1.5 for text planning.

The endpoint is OpenAI-compatible (SSE chat completions, `image_url` data-URL
parts for vision models), so this subclasses the compatible provider and only
adds what NIM itself needs:

- The key is required. NIM answers HTTP 401 to an anonymous call; better to
  say so before the request, with the env var to set.
- Nemotron reasoning models (llama-3.nemotron-*, nemotron-*) think for
  seconds before the first command line. Like Ollama's thinking off, the
  request carries `chat_template_kwargs: {"thinking": false}` unless config
  turns it on (Sayclick wants the first token fast; a middle click cannot
  wait out a chain of thought). The field is NIM's documented switch;
  non-Nemotron models never receive it.
"""

from __future__ import annotations

from typing import Sequence

from .base import Frame, Message, ProviderError
from .openai_compatible import OpenAICompatibleProvider


def nemotron_thinking(model: str) -> bool:
    """True when the model is a Nemotron reasoning build (turn its thinking off)."""
    lowered = model.lower()
    return "nemotron" in lowered


class NIMProvider(OpenAICompatibleProvider):
    vendor = "nim"

    def __init__(self, model: str, api_key: str | None, base_url: str):
        super().__init__(model, api_key, base_url)
        # Nemotron thinks by default; NIM's own switch turns that off per
        # request. config.reasoning_effort (an OpenRouter/DeepSeek field) is
        # not read: NIM rejects it.
        self.thinking_off = nemotron_thinking(model) and not self.reasoning_effort
        # These text planners share the transport with vision models. Reject
        # images locally before encoding any screen content or making a call.
        self.supports_images = model.lower() not in {
            "nvidia/llama-3.3-nemotron-super-49b-v1.5",
            "nvidia/llama-3.1-nemotron-70b-instruct",
        }

    def headers(self) -> dict[str, str]:
        if not self._key:
            raise ProviderError("no NVIDIA NIM API key (set NVIDIA_API_KEY, from build.nvidia.com)")
        return super().headers()

    def payload(self, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
        if images and not self.supports_images:
            raise ProviderError(
                "Text-only NVIDIA model. Select a vision model in Settings > Models and run the vision check."
            )
        p = super().payload(messages, images, max_tokens)
        if self.thinking_off:
            p["chat_template_kwargs"] = {"thinking": False}
        return p


def create(model: str, config) -> NIMProvider:
    return NIMProvider(model, config.api_key("nim"), config.base_url("nim"))
