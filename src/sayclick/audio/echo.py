"""Conservative PCM playback-reference rejection for Live voice.

This is not room/acoustic echo cancellation: it removes a highly correlated
copy of the emitted 24 kHz PCM (such as a loopback), without muting the mic
while the assistant speaks. Uncertain matches are passed through unchanged.
References are transient, bounded, and never logged or sent to a provider.
"""

from __future__ import annotations

import array
import sys

try:
    import numpy as np  # bundled on macOS with local STT; optional elsewhere
except Exception:  # optional wheel may be absent or incompatible
    np = None

RATE = 24_000
MAX_REFERENCE_S = 8
LOOKBACK_S = 1.25
LOOKAHEAD_S = 0.12
MIN_MATCH = 0.97  # high confidence only; distinct speech must pass through


def pcm_samples(pcm: bytes) -> array.array:
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def pcm_bytes(samples: array.array) -> bytes:
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


class PlaybackEcho:
    def __init__(self) -> None:
        self.samples = array.array("h")
        self.start = 0.0

    def clear(self) -> None:
        self.samples = array.array("h")
        self.start = 0.0

    @property
    def end(self) -> float:
        return self.start + len(self.samples) / RATE

    def record(self, pcm: bytes, start: float) -> None:
        """Append output using its estimated client playback schedule."""
        if np is None:
            return  # no extra dependency and no slow Python correlation loop
        samples = pcm_samples(pcm)
        if not samples:
            return
        if not self.samples or abs(start - self.end) > 0.05:
            self.samples = array.array("h")
            self.start = start
        self.samples.extend(samples)
        excess = len(self.samples) - RATE * MAX_REFERENCE_S
        if excess > 0:
            del self.samples[:excess]
            self.start += excess / RATE

    def interrupted(self, now: float) -> None:
        """Drop queued future playback but retain the possible acoustic tail."""
        keep = max(0, int((now + LOOKAHEAD_S - self.start) * RATE))
        del self.samples[keep:]

    def filter(self, pcm: bytes, now: float) -> tuple[bytes, bool]:
        # Only normal microphone chunks. Never delay/buffer instructions.
        if not self.samples or now - self.end > LOOKBACK_S or len(pcm) % 2:
            return pcm, False
        mic = pcm_samples(pcm)
        n = len(mic)
        if not RATE // 50 <= n <= RATE * 80 // 1000:
            return pcm, False
        mic_energy = sum(v * v for v in mic)
        if mic_energy < n * 100 ** 2:
            return pcm, False
        low = max(0, int((now - LOOKBACK_S - self.start) * RATE))
        high = min(len(self.samples) - n, int((now + LOOKAHEAD_S - self.start) * RATE))
        if high < low:
            return pcm, False
        # Vectorized full-rate correlation: exact lag, bounded search and no
        # long Python loop on the audio pump. NumPy is optional; without it
        # record() never retains samples and filter() passes the mic through.
        signal = np.asarray(mic, dtype=np.float32)
        ref = np.asarray(self.samples[low:high + n], dtype=np.float32)
        dot = np.correlate(ref, signal, mode="valid").astype(np.float64)
        cumulative = np.concatenate(([0.0], np.cumsum(ref * ref, dtype=np.float64)))
        energy = cumulative[n:] - cumulative[:-n]
        good = energy > 0
        if not np.any(good):
            return pcm, False
        gain = np.divide(dot, energy, out=np.zeros_like(dot), where=good)
        corr2 = np.divide(dot * dot, mic_energy * energy, out=np.zeros_like(dot), where=good)
        corr2[(np.abs(gain) < 0.01) | (np.abs(gain) > 4)] = 0
        offset = int(np.argmax(corr2))
        if corr2[offset] < MIN_MATCH ** 2:
            return pcm, False
        # Subtract the fitted echo, not the whole microphone chunk. Quiet
        # independent speech remains in the residual; uncertain input passes.
        residual = array.array("h", np.clip(np.rint(signal - gain[offset] * ref[offset:offset + n]),
                                            -32768, 32767).astype(np.int16).tolist())
        return pcm_bytes(residual), True
