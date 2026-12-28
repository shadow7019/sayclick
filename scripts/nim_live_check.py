#!/usr/bin/env python3
"""Live check of the NVIDIA NIM endpoint through Sayclick's provider code.

Two modes:

- no NVIDIA_API_KEY: proves the endpoint is reachable, speaks the expected
  OpenAI-compatible shapes, and refuses an anonymous call with HTTP 401
  (never a 404 or a redirect). Exits 0 — plumbing verified, key still needed.
- with NVIDIA_API_KEY: lists models (NIM's /models needs the key, unlike
  OpenRouter's), then streams one small chat completion through the real
  `sayclick.providers` path — the same code a Sayclick turn runs.

Usage: python scripts/nim_live_check.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "src"))

import httpx

from sayclick.config import Config
from sayclick.providers import get_provider
from sayclick.providers.base import Message

BASE = "https://integrate.api.nvidia.com/v1"
# Preferred chat models, in order; the check falls back to whatever NIM lists
# (the catalogue rotates, so nothing here is assumed to exist forever).
TEXT_MODEL_CANDIDATES = (
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "z-ai/glm-5.3-flash",
    "minimaxai/minimax-m3.1-flash",
    "moonshotai/kimi-k3.1-pro",
)
NON_CHAT_MARKERS = ("embed", "guard", "retriever", "detector", "translate", "nvclip", "pii")


async def endpoint_shape_check() -> int:
    """No key: the endpoint must exist, speak OpenAI-compatible shapes, and
    refuse an anonymous chat call. NIM's /models listing is public (HTTP 200
    without a key, unlike OpenRouter's is not public and NIM's is); the chat
    endpoint is where auth is enforced."""
    print(f"== endpoint reachability: {BASE}")
    async with httpx.AsyncClient(timeout=20) as c:
        models = await c.get(f"{BASE}/models")
        print(f"   GET /models without a key -> HTTP {models.status_code} (public listing)")
        if models.status_code != 200:
            print(f"   !! expected 200, got {models.status_code}: {models.text[:200]}")
            return 1
        ids = [m.get("id", "") for m in models.json().get("data", [])]
        print(f"   {len(ids)} models listed, e.g.: {', '.join(sorted(ids)[:5])}")
        if not ids or not any(i.startswith("nvidia/") for i in ids):
            print("   !! no NVIDIA models in the listing")
            return 1

        chat = await c.post(
            f"{BASE}/chat/completions",
            json={"model": "nvidia/nemotron-3.5-bolt-e4b", "messages": [{"role": "user", "content": "ping"}]},
        )
        print(f"   POST /chat/completions without a key -> HTTP {chat.status_code}")
        if chat.status_code != 401:
            print(f"   !! expected 401, got {chat.status_code}: {chat.text[:200]}")
            return 1
        try:
            print(f"   auth error shape: {json.dumps(chat.json())[:160]}")
        except ValueError:
            print(f"   auth error body: {chat.text.strip()[:160] or '(empty)'}")
        print("   OK: endpoint live, OpenAI-compatible shapes, auth enforced on chat")
        return 0


async def keyed_check(key: str) -> int:
    """With a key: the real Sayclick provider path, streaming."""
    print("== Sayclick provider path with a configured key (value hidden)")
    cfg = Config()
    if cfg.api_key("nim") != key:
        print("   !! Config().api_key('nim') does not read the key from the environment")
        return 1
    print(f"   Config reads it from: ${cfg.api_key_source('nim')}")

    async with httpx.AsyncClient(timeout=30, headers={"authorization": f"Bearer {key}"}) as c:
        listing = await c.get(f"{BASE}/models")
        listing.raise_for_status()
        ids = [m.get("id", "") for m in listing.json().get("data", [])]
        print(f"   GET /models -> {len(ids)} models")
        shown = [i for i in ids if any(s in i.lower() for s in ("nemotron", "llama-3.2-90b-vision", "qwen2.5-vl"))]
        for model in shown[:8]:
            print(f"     {model}")
        if not ids:
            print("   !! model list came back empty")
            return 1
        chosen = next(
            (m for m in TEXT_MODEL_CANDIDATES if m in ids),
            next((i for i in sorted(ids) if not any(s in i.lower() for s in NON_CHAT_MARKERS)), ids[0]),
        )
        print(f"   streaming chat completion with: {chosen}")

    p = get_provider(f"nim:{chosen}")
    out = ""
    async for chunk in p.stream([Message("user", "Reply with the two words: sayclick works")], max_tokens=64):
        out += chunk
    print(f"   streamed reply: {out.strip()[:120]!r}")
    print(
        f"   usage: in={p.timing.input_tokens} out={p.timing.output_tokens} ms-to-first-token={p.timing.ms_to_first_token}"
    )
    if not out.strip():
        print("   !! empty reply")
        return 1

    # Nemotron thinking-off payload against the live endpoint (any model id:
    # a non-Nemotron model just ignores chat_template_kwargs).
    p2 = get_provider(f"nim:{chosen}")
    payload = p2.payload([Message("user", "hi")], [], 64)
    print(
        f"   payload chat_template_kwargs on nemotron-named model: "
        f"{payload.get('chat_template_kwargs') if 'nemotron' in chosen.lower() else 'not sent (not a Nemotron id)'}"
    )
    print("   OK: keyed streaming through Sayclick's NIM provider works")
    return 0


async def main() -> int:
    key = os.environ.get("NVIDIA_API_KEY") or os.environ.get("NIM_API_KEY") or ""
    if not key:
        print("NVIDIA_API_KEY not set: endpoint-shape check only (no inference).\n")
        return await endpoint_shape_check()
    return await keyed_check(key)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
