"""NVIDIA NIM provider (`nim:<model>`, alias `nvidia:<model>`).

The real endpoint (https://integrate.api.nvidia.com/v1) is never called: the
stream tests answer from an httpx.MockTransport, and the env tests only read
variables. What is pinned here:

- the spec resolves, needs a model, and `nvidia:` is an alias for `nim:`;
- the key is required and its message names NVIDIA_API_KEY (a plain HTTP 401
  from NIM would only say "unauthorized" with no fix in it);
- NVIDIA_API_KEY wins, NIM_API_KEY is the fallback;
- Nemotron models get `chat_template_kwargs: {"thinking": false}` (their
  default chain of thought would sit between the click and the command) and
  non-Nemotron models never do;
- streaming parses NIM's OpenAI-shaped SSE: text deltas, usage, truncation;
- the base URL is integrate.api.nvidia.com by default and follows config.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import httpx
import pytest

from sayclick.config import Config, DEFAULT_BASE_URLS, DEFAULT_KEY_ENVS, split_spec
from sayclick.first_model import STATIC_DEFAULTS
from sayclick.providers import VENDORS, get_provider, spec_problem
from sayclick.providers.base import Message, ProviderError
from sayclick.providers.nim import NIMProvider, nemotron_thinking
from sayclick.server.dispatch import VENDOR_NAMES

VISION_MODEL = "meta/llama-3.2-90b-vision-instruct"
NEMOTRON_MODEL = "nvidia/llama-3.3-nemotron-super-49b-v1.5"
KEY = "nvapi-test0000secret0000value000000"


def clear_keys(monkeypatch):
    for envs in DEFAULT_KEY_ENVS.values():
        for name in envs:
            monkeypatch.delenv(name, raising=False)


def sse(text: str, usage: dict | None = None) -> httpx.Response:
    events = [{"choices": [{"delta": {"content": text}}]}]
    if usage:
        events.append({"choices": [], "usage": usage})
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


def run_stream(provider, replies):
    seen: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "headers": dict(request.headers), "body": json.loads(request.content)})
        return replies.pop(0)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))

    async def go():
        out = ""
        async for chunk in provider.stream([Message("user", "open Safari and search for raincoats")]):
            out += chunk
        return out

    with patch("sayclick.providers._http.client", return_value=client):
        return asyncio.run(go()), seen


# ---------------------------------------------------------------- the spec
def test_nim_is_a_known_vendor_with_nvidia_alias():
    assert VENDORS["nim"] == "nim"
    assert VENDORS["nvidia"] == "nim"


def test_the_spec_needs_a_model():
    assert spec_problem("nim:") == "provider spec 'nim:' needs a model, e.g. nim:<model>"
    assert spec_problem(f"nim:{VISION_MODEL}") is None
    assert spec_problem(f"nvidia:{NEMOTRON_MODEL}") is None


def test_get_provider_builds_a_nim_provider(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    p = get_provider(f"nim:{VISION_MODEL}")
    assert isinstance(p, NIMProvider)
    assert p.vendor == "nim"
    assert p.name == f"nim:{VISION_MODEL}"
    assert p.base_url == "https://integrate.api.nvidia.com/v1"
    assert p.supports_images
    # The alias resolves to the same module and the same vendor name.
    alias = get_provider(f"nvidia:{VISION_MODEL}")
    assert isinstance(alias, NIMProvider)
    assert alias.name == f"nim:{VISION_MODEL}"


# ---------------------------------------------------------------- the key
def test_a_missing_key_is_said_before_any_request(monkeypatch):
    clear_keys(monkeypatch)
    p = NIMProvider(VISION_MODEL, None, "https://integrate.api.nvidia.com/v1")
    with pytest.raises(ProviderError, match="NVIDIA_API_KEY"):
        p.headers()


def test_nvidia_api_key_wins_nim_api_key_is_the_fallback(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NIM_API_KEY", "nvapi-fallback")
    assert Config().api_key("nim") == "nvapi-fallback"
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    assert Config().api_key("nim") == KEY
    assert Config().api_key_source("nim") == "NVIDIA_API_KEY"


def test_the_key_rides_as_a_bearer_token(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    p = get_provider(f"nim:{VISION_MODEL}")
    _, (call,) = run_stream(p, [sse("click 120 240")])
    assert call["headers"].get("authorization") == f"Bearer {KEY}"


# ---------------------------------------------------------------- payload
def test_nemotron_thinking_is_off_and_others_are_untouched(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)

    _, (nemotron_call,) = run_stream(get_provider(f"nim:{NEMOTRON_MODEL}"), [sse("open Mail")])
    assert nemotron_call["body"]["chat_template_kwargs"] == {"thinking": False}

    _, (vision_call,) = run_stream(get_provider(f"nim:{VISION_MODEL}"), [sse("click 1 2")])
    assert "chat_template_kwargs" not in vision_call["body"]

    # The NIM model id goes through as-is: NIM routes on the full
    # `org/model` id, and no Sayclick prefix may creep in.
    assert nemotron_call["body"]["model"] == NEMOTRON_MODEL
    assert vision_call["body"]["model"] == VISION_MODEL


def test_nemotron_thinking_detection():
    assert nemotron_thinking(NEMOTRON_MODEL)
    assert nemotron_thinking("nvidia/llama-3.1-nemotron-70b-instruct")
    assert nemotron_thinking("nvidia/nemotron-4-340b-instruct")
    assert not nemotron_thinking(VISION_MODEL)
    assert not nemotron_thinking("deepseek-ai/deepseek-r1")


def test_images_go_out_as_data_url_parts(monkeypatch):
    from sayclick.providers.base import Frame

    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    frame = Frame(b"\xff\xd8jpeg-bytes", 320, 200, 0.0)
    p = get_provider(f"nim:{VISION_MODEL}")
    seen: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return sse("clicked")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))

    async def go():
        async for _ in p.stream([Message("user", "what is highlighted?")], images=[frame]):
            pass

    with patch("sayclick.providers._http.client", return_value=client):
        asyncio.run(go())
    parts = seen[0]["messages"][-1]["content"]
    assert parts[0]["type"] == "image_url"
    assert parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


# ---------------------------------------------------------------- streaming
def test_stream_yields_text_and_usage(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    p = get_provider(f"nim:{VISION_MODEL}")
    text, _ = run_stream(
        p,
        [sse("click ", {"prompt_tokens": 900, "completion_tokens": 40})],
    )
    assert text == "click "
    assert p.timing.input_tokens == 900
    assert p.timing.output_tokens == 40


def test_a_truncated_reply_is_marked(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    events = [{"choices": [{"delta": {"content": "click 1"}, "finish_reason": "length"}]}]
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    reply = httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    p = get_provider(f"nim:{VISION_MODEL}")
    _, _ = run_stream(p, [reply])
    assert p.timing.truncated


def test_an_nim_error_surfaces_with_the_vendor_name(monkeypatch):
    clear_keys(monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    reply = httpx.Response(401, text=json.dumps({"detail": "Invalid API key"}),
                           headers={"content-type": "application/json"})
    p = get_provider(f"nim:{VISION_MODEL}")
    with pytest.raises(ProviderError, match="HTTP 401"):
        run_stream(p, [reply])


# ---------------------------------------------------------------- config
def test_the_base_url_is_nims_and_follows_config():
    assert DEFAULT_BASE_URLS["nim"] == "https://integrate.api.nvidia.com/v1"
    cfg = Config(base_urls={**DEFAULT_BASE_URLS, "nim": "http://127.0.0.1:8000/v1"})
    p = NIMProvider(VISION_MODEL, KEY, cfg.base_url("nim"))
    assert p.base_url == "http://127.0.0.1:8000/v1"


def test_key_envs_list_nim():
    assert DEFAULT_KEY_ENVS["nim"] == ["NVIDIA_API_KEY", "NIM_API_KEY"]


# ---------------------------------------------------------------- surfaces
def test_every_surface_knows_nim(monkeypatch):
    from sayclick.cli import KEY_ENV_FOR, APP_PROVIDERS, _key_vendor, _vendor_has_key

    clear_keys(monkeypatch)
    assert _key_vendor(f"nim:{VISION_MODEL}") == "nim"
    assert _key_vendor(f"nvidia:{NEMOTRON_MODEL}") == "nim"
    assert not _vendor_has_key(Config(), f"nim:{VISION_MODEL}")
    monkeypatch.setenv("NVIDIA_API_KEY", KEY)
    assert _vendor_has_key(Config(), f"nim:{VISION_MODEL}")
    assert KEY_ENV_FOR["nim"] == "NVIDIA_API_KEY"
    assert APP_PROVIDERS["nim"] == "nim"
    # The app lowercases the Settings name before the lookup.
    assert APP_PROVIDERS["nvidia nim"] == "nim"
    assert APP_PROVIDERS["nvidia"] == "nim"
    assert VENDOR_NAMES["nim"] == "NVIDIA NIM"


def test_the_default_model_for_a_nim_key_is_a_vision_model():
    picks = dict(STATIC_DEFAULTS)
    assert "nim" in picks
    # Sayclick drives a screen: the fallback default for a keyed vendor must
    # read images, so it is a NIM vision id, not a text-only Nemotron.
    assert "vision" in picks["nim"] or "vl" in picks["nim"]


def test_split_spec_keeps_the_org_slash_model_id():
    assert split_spec(f"nim:{NEMOTRON_MODEL}") == ("nim", NEMOTRON_MODEL)


def test_nim_text_planner_rejects_images_before_encoding():
    planner = get_provider(f"nim:{NEMOTRON_MODEL}")
    assert not planner.supports_images
    assert get_provider(f"nim:{VISION_MODEL}").supports_images
    with pytest.raises(ProviderError, match="Text-only"):
        planner.payload([Message("user", "Read the screen")], [object()], 32)
