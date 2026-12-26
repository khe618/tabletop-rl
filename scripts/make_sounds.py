"""Makes the sounds in ``ui/static/games/sounds`` that aren't Wingspan's (some of those are shared). Needs
numpy and ffmpeg.

    python scripts/make_sounds.py [name ...]

Every sound is built as the thing it stands for would ring: a struck body is a few decaying
tones that aren't in tune with each other plus a click, paper and cards are short bursts of
filtered noise, and everything stands in the same small room.
"""

from __future__ import annotations

import subprocess
import sys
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

    def wood(self, at: float, pitch: float, gain: float = 1.0) -> None:
        self.body(at, [(pitch, .035, 1), (pitch * 2.57, .022, .55), (pitch * 4.3, .012, .35), (pitch * 6.9, .006, .2)], gain)
        self.burst(at, .012, 900, 5000, .22 * gain)
        self.body(at, [(pitch * .42, .03, .5)], gain)       # the table under it

    def bar(self, at: float, pitch: float, gain: float = 1.0) -> None:
        """A wooden bar over a tube, struck with a soft mallet."""
        self.body(at, [(pitch, .22, 1), (pitch * 3.93, .05, .22), (pitch * 9.1, .015, .06)], gain)
        self.burst(at, .01, 300, 1800, .1 * gain)

    def coin(self, at: float, pitch: float, gain: float = 1.0) -> None:
        self.body(at, [(pitch, .09, .6), (pitch * 1.48, .12, 1), (pitch * 2.09, .07, .6), (pitch * 2.71, .05, .45), (pitch * 3.4, .03, .3)], gain)
        self.burst(at, .006, 3000, 12000, .3 * gain)

    def card(self, at: float, gain: float = 1.0) -> None:
        self.burst(at, .018, 1200, 6500, gain, rise=.004)
        self.burst(at + .004, .03, 180, 700, .35 * gain)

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


def build(s: Take) -> None:        # a wooden house, set down and tapped
    s.wood(.01, 410)
    s.wood(.12, 470, .55)


def road(s: Take) -> None:         # a stick slid into place
    s.burst(.0, .09, 700, 3000, .1, rise=.03)
    s.wood(.09, 620, .9)


def robber(s: Take) -> None:       # a heavy figure put down after a swish of its cloak
    s.burst(0, .22, 250, 1400, .2, rise=.09)
    s.body(.2, [(82, .09, 1), (131, .06, .7), (240, .03, .4)])
    s.wood(.2, 190, .7)


def offer(s: Take) -> None:        # cards held out
    s.card(.0, .6)
    s.card(.07, .5)
    s.bar(.1, 392, .8)


def yes(s: Take) -> None:
    s.bar(0, 392)
    s.bar(.1, 523.3)


def no(s: Take) -> None:
    s.wood(0, 230)
    s.wood(.11, 185, .7)


def deal(s: Take) -> None:         # cards change hands
    for i in range(4):
        s.card(.055 * i, .5 + .1 * (i % 2))
    s.bar(.24, 523.3, .8)
    s.bar(.34, 659.3, .8)


def shuffle(s: Take) -> None:      # a riffle, then the deck is knocked square
    at = 0.0
    for i in range(26):
        s.burst(at, .012, 1500, 7000, .35 + .3 * s.rng.random(), rise=.001)
        at += .017 * (1 - .4 * np.sin(np.pi * i / 26)) * s.rng.uniform(.7, 1.3)
    s.burst(at + .03, .12, 900, 4500, .25, rise=.05)
    s.card(at + .17, 1)


def coin(s: Take) -> None:
    s.coin(0, 2350)
    s.coin(.045, 2480, .35)


def buy(s: Take) -> None:          # coins on the table, and a card taken
    s.coin(0, 2250, .7)
    s.coin(.07, 2600, .6)
    s.coin(.115, 2380, .4)
    s.card(.2, .8)


def trash(s: Take) -> None:        # a card torn up
    y = s.noise(.34, 1300, 7500)
    n = len(y)
    grain = np.repeat(s.rng.gamma(.6, 1, n // 90 + 1), 90)[:n]
    grain = np.convolve(grain, np.hanning(120) / 60, "same")
    s.add(0, y * grain * np.sin(np.pi * np.linspace(0, 1, n) ** .6), .6)


def attack(s: Take) -> None:       # a war drum, twice
    for at, gain in ((0, .75), (.17, 1)):
        t = np.arange(int(.7 * RATE)) / RATE
        s.add(at, np.sin(2 * np.pi * (74 * t + 1.3 * (1 - np.exp(-t / .03)))) * np.exp(-t / .13), gain)
        s.body(at, [(168, .07, .4), (251, .05, .25)], gain)
        s.burst(at, .03, 200, 2200, .22 * gain)


def gem(s: Take) -> None:          # a heavy poker chip on others
    s.body(0, [(2900, .02, .8), (4350, .014, .6), (6700, .008, .35), (1240, .016, .6)], .8)
    s.burst(0, .012, 1500, 9000, .3)
    s.body(.038, [(3050, .016, .5), (1300, .012, .4)], .45)


def clack(s: Take, at: float, gain: float) -> None:      # one glazed tile against another
    pitch = 1750 * s.rng.uniform(.9, 1.12)
    s.body(at, [(pitch, .02, .9), (pitch * 1.83, .014, .7), (pitch * 3.1, .008, .4), (pitch * .37, .022, .5)], gain)
    s.burst(at, .008, 1200, 7000, .25 * gain)


def tile(s: Take) -> None:
    clack(s, 0, .9)
    clack(s, .031, .25)


def bag(s: Take) -> None:          # tiles poured out of a cloth bag
    s.burst(0, .5, 250, 1500, .12, rise=.12)
    for at in np.sort(s.rng.beta(1.6, 2.2, 26)) * .62:
        clack(s, .04 + at, s.rng.uniform(.25, .8))


def lay(s: Take) -> None:          # a square of thick cardboard, laid on the table
    s.burst(0, .05, 500, 2600, .16, rise=.02)
    s.body(.05, [(150, .03, .8), (262, .02, .5), (540, .012, .35)])
    s.burst(.05, .025, 400, 3500, .4)


def meeple(s: Take) -> None:       # a small wooden figure stood up
    s.wood(0, 880, .9)
    s.wood(.06, 960, .3)


def train(s: Take) -> None:        # a plastic car clicks onto the track
    s.body(0, [(1150, .014, .9), (2050, .01, .6), (3300, .006, .4), (420, .02, .6)])
    s.burst(0, .01, 900, 6000, .35)
    s.body(.045, [(980, .012, .6), (380, .018, .5)], .6)


def whistle(s: Take) -> None:      # a steam engine far off: one chord, twice
    for at, long in ((0, .28), (.38, .72)):
        n = int(long * RATE)
        t = np.arange(n) / RATE
        swell = np.minimum(1, t / .05) * np.minimum(1, (long - t) / .14)
        bend = 1 - .025 * np.exp(-t / .04) - .02 * np.maximum(0, (t - long + .14) / .14)
        y = sum(a * np.sin(2 * np.pi * np.cumsum(f * bend) / RATE + 4 * np.sin(2 * np.pi * 5 * t) * .02)
                for f, a in ((370, 1), (440, .8), (554, .7), (659, .45), (740, .2)))
        s.add(at, swell * (y + .5 * s.noise(long, 700, 3500)[:n]))


def button(s: Take) -> None:       # sewing buttons dropped on each other
    for at, gain in ((0, .8), (.05, .45), (.083, .25)):
        pitch = 2100 * s.rng.uniform(.92, 1.1)
        s.body(at, [(pitch, .01, .8), (pitch * 1.6, .008, .5), (pitch * .5, .012, .5)], gain)
        s.burst(at, .006, 1500, 8000, .25 * gain)


def cloth(s: Take) -> None:        # a patch is smoothed down, and four stitches
    s.burst(0, .16, 300, 2200, .5, rise=.05)
    for i in range(4):
        s.burst(.17 + .062 * i, .018, 1800, 6500, .5 + .08 * i, rise=.003)
        s.body(.17 + .062 * i, [(310, .012, .4)])


def score(s: Take) -> None:
    for i, pitch in enumerate((440, 554.4, 659.3)):
        s.bar(.075 * i, pitch, .8 + .1 * i)


# seconds, and the peak in dB
SOUNDS = {build: (.4, -17), road: (.32, -19), robber: (.7, -14), offer: (.8, -25), yes: (.9, -23), no: (.4, -18), deal: (1.1, -22), shuffle: (.75, -20),
          coin: (.6, -23), buy: (.6, -21), trash: (.4, -17), attack: (.95, -13),
          gem: (.25, -20), tile: (.25, -20), bag: (.95, -21), lay: (.3, -16), meeple: (.3, -19), train: (.25, -20), whistle: (1.35, -27),
          button: (.3, -21), cloth: (.55, -21), score: (.9, -23)}


def main(names: list[str]) -> None:
    for make, (seconds, peak) in SOUNDS.items():
        if names and make.__name__ not in names:
            continue
        s = Take(seconds, zlib.crc32(make.__name__.encode()))
        make(s)
        pcm = (s.done(peak) * 32767).round().astype("<i2").tobytes()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-",
                        "-b:a", "96k", "-map_metadata", "-1", str(OUT / f"{make.__name__}.mp3")], input=pcm, check=True)


if __name__ == "__main__":
    main(sys.argv[1:])
