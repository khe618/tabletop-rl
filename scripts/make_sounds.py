"""Makes ``lay.mp3`` in ``ui/static/games/sounds``: a square of thick cardboard, laid on the
table. Every other sound there is a recording made with an AI sound generator (Codex's), with
nothing here to make it again. Needs numpy and ffmpeg.

    python scripts/make_sounds.py

A struck body is a few decaying tones that aren't in tune with each other plus a click, in a
small room.
"""

from __future__ import annotations

import subprocess
import zlib
from pathlib import Path

import numpy as np

RATE = 44100
OUT = Path(__file__).parents[1] / "tabletop_rl/ui/static/games/sounds"


class Take:
    """A recording to add things to, at a time in seconds."""

    def __init__(self, seconds: float, seed: int):
        self.x = np.zeros(int(seconds * RATE))
        self.rng = np.random.default_rng(seed)

    def add(self, at: float, y: np.ndarray, gain: float = 1.0) -> None:
        i = int(at * RATE)
        n = min(len(y), len(self.x) - i)
        self.x[i:i + n] += gain * y[:n]

    def noise(self, seconds: float, low: float, high: float) -> np.ndarray:
        """Noise between two frequencies, with soft edges, at an RMS of 1."""
        n = int(seconds * RATE)
        f = np.fft.rfftfreq(n, 1 / RATE)
        shape = 1 / (1 + (low / np.maximum(f, 1)) ** 6) / (1 + (f / high) ** 6)
        y = np.fft.irfft(np.fft.rfft(self.rng.standard_normal(n)) * np.sqrt(shape), n)
        return y / (y.std() + 1e-9)

    def burst(self, at: float, seconds: float, low: float, high: float, gain: float, rise: float = 0.002) -> None:
        y = self.noise(seconds, low, high)
        t = np.arange(len(y)) / RATE
        self.add(at, y * np.minimum(1, t / rise) * np.exp(-5 * t / seconds), gain)

    def body(self, at: float, modes: list[tuple[float, float, float]], gain: float = 1.0) -> None:
        """Something struck: (frequency, how long it rings in s, loudness) for each tone, none quite the same twice."""
        t = np.arange(int(6 * max(m[1] for m in modes) * RATE)) / RATE
        y = np.zeros(len(t))
        for f, ring, loud in modes:
            f *= 1 + self.rng.normal(0, 0.006)
            y += loud * np.exp(-t / ring) * np.sin(2 * np.pi * f * t + self.rng.uniform(0, 0.6))
        self.add(at, y * np.minimum(1, t / 0.0008), gain)

    def done(self, peak: float) -> np.ndarray:
        """In a small room, at the loudness it plays at (dB below full)."""
        t = np.arange(int(.16 * RATE)) / RATE
        room = self.rng.standard_normal(len(t)) * np.exp(-t / .035) * (t > .004)
        room = np.convolve(room, np.ones(6) / 6, "same")          # walls take the highs
        n = len(self.x) + len(room)
        wet = np.fft.irfft(np.fft.rfft(self.x, n) * np.fft.rfft(room / np.sqrt((room ** 2).sum()), n), n)[:len(self.x)]
        y = self.x + .16 * wet
        y[-441:] *= np.linspace(1, 0, 441)
        return y / np.abs(y).max() * 10 ** (peak / 20)


def lay(s: Take) -> None:          # a square of thick cardboard, laid on the table
    s.burst(0, .05, 500, 2600, .16, rise=.02)
    s.body(.05, [(150, .03, .8), (262, .02, .5), (540, .012, .35)])
    s.burst(.05, .025, 400, 3500, .4)


def main() -> None:
    seconds, peak = .3, -16         # the peak in dB
    s = Take(seconds, zlib.crc32(b"lay"))
    lay(s)
    pcm = (s.done(peak) * 32767).round().astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-",
                    "-b:a", "96k", "-map_metadata", "-1", str(OUT / "lay.mp3")], input=pcm, check=True)


if __name__ == "__main__":
    main()
