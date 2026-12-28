"""Synthetic PCM checks; no real microphone or provider required."""

import array
import math
import random

import pytest

from sayclick.audio import echo
from sayclick.audio.echo import PlaybackEcho, RATE, pcm_bytes, pcm_samples


def playback():
    rng = random.Random(24)
    return array.array(
        "h",
        (
            int(
                7000 * math.sin(2 * math.pi * (210 * i / RATE + 80 * (i / RATE) ** 2))
                + 2000 * math.sin(2 * math.pi * 489 * i / RATE)
                + rng.randint(-500, 500)
            )
            for i in range(RATE * 2)
        ),
    )


@pytest.mark.skipif(echo.np is None, reason="optional vectorized echo filter unavailable")
def test_delayed_attenuated_playback_copy_is_removed():
    e = PlaybackEcho()
    wav = playback()
    e.record(pcm_bytes(wav), 10)
    mic = array.array("h", (int(x * 0.65) for x in wav[10003:10963]))
    filtered, matched = e.filter(pcm_bytes(mic), 10.6)
    assert matched
    assert len(filtered) == len(mic) * 2
    assert max(abs(x) for x in pcm_samples(filtered)) <= 2


@pytest.mark.skipif(echo.np is None, reason="optional vectorized echo filter unavailable")
def test_unrelated_voice_is_preserved_even_during_playback():
    e = PlaybackEcho()
    e.record(pcm_bytes(playback()), 10)
    rng = random.Random(23)
    user = pcm_bytes(array.array("h", (rng.randint(-5000, 5000) for _ in range(960))))
    assert e.filter(user, 10.9) == (user, False)


@pytest.mark.skipif(echo.np is None, reason="optional vectorized echo filter unavailable")
def test_echo_subtraction_preserves_overlapping_voice_residual():
    e = PlaybackEcho()
    wav = playback()
    e.record(pcm_bytes(wav), 10)
    user = [int(600 * math.sin(2 * math.pi * 113 * i / RATE)) for i in range(960)]
    mic = pcm_bytes(array.array("h", (round(0.65 * x + y) for x, y in zip(wav[10003:10963], user))))
    residual, matched = e.filter(mic, 10.6)
    assert matched
    assert max(abs(x) for x in pcm_samples(residual)) > 400
    error_energy = sum((x - y) ** 2 for x, y in zip(pcm_samples(residual), user))
    assert error_energy < sum(y * y for y in user) * 0.05


@pytest.mark.skipif(echo.np is None, reason="optional vectorized echo filter unavailable")
def test_expired_and_flushed_future_audio_is_not_used():
    e = PlaybackEcho()
    wav = playback()
    e.record(pcm_bytes(wav), 10)
    mic = pcm_bytes(wav[30000:30960])
    assert e.filter(mic, 20) == (mic, False)
    e.interrupted(10.1)
    assert e.end <= 10.22
    assert e.filter(mic, 11.3) == (mic, False)
    e.record(pcm_bytes(array.array("h", [1000]) * (RATE * 12)), 30)
    assert len(e.samples) <= RATE * echo.MAX_REFERENCE_S


def test_no_optional_numpy_never_drops_microphone_pcm(monkeypatch):
    monkeypatch.setattr(echo, "np", None)
    e = PlaybackEcho()
    mic = pcm_bytes(array.array("h", [1000]) * 960)
    e.record(mic, 10)
    assert not e.samples
    assert e.filter(mic, 10) == (mic, False)
