"""Make the Wingspan table's bird pictures from full-size paintings.

    python scripts/wingspan_art.py FOLDER [bird_id ...]

``FOLDER`` holds ``<bird id>.png``, painted on plain cream paper. The paper is turned white, so that a
card can multiply the picture onto its own colour and no edge shows, the empty margin is cut off, and
the result is saved small as ``tabletop_rl/ui/static/games/wingspan_birds/<bird id>.webp``. Needs ffmpeg.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tabletop_rl/ui/static/games/wingspan_birds"
BIRDS = {b["id"] for b in json.loads((ROOT / "tabletop_rl/games/wingspan/data/birds.json").read_text(encoding="utf-8"))}
SIZE = 480          # the longer side, in pixels: a card shows it at up to 224, twice that on a sharp screen


def read(path: Path) -> np.ndarray:
    size = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True, check=True).stdout.strip().split(",")
    w, h = map(int, size[:2])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(np.float32)


def convert(src: Path, dst: Path) -> tuple[int, int, int]:
    a = read(src)
    h, w, _ = a.shape
    rim = np.concatenate([a[:12].reshape(-1, 3), a[:, :12].reshape(-1, 3), a[:, -12:].reshape(-1, 3)])
    paper = np.percentile(rim, 25, axis=0)              # a little below the paper's grain, which goes too
    a = np.clip(a / paper, 0, 1) * 255
    ink = (a.min(2) < 225)
    rows, cols = np.flatnonzero(ink.mean(1) > 0.004), np.flatnonzero(ink.mean(0) > 0.004)
    pad = 14
    y0, y1 = max(rows[0] - pad, 0), min(rows[-1] + pad, h)
    x0, x1 = max(cols[0] - pad, 0), min(cols[-1] + pad, w)
    a = a[y0:y1, x0:x1].astype(np.uint8)
    h, w, _ = a.shape
    scale = SIZE / max(h, w)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-",
                    "-vf", f"scale={round(w * scale)}:{round(h * scale)}:flags=lanczos", "-c:v", "libwebp",
                    "-quality", "80", "-compression_level", "6", str(dst)], input=a.tobytes(), check=True)
    return round(w * scale), round(h * scale), dst.stat().st_size // 1024


if __name__ == "__main__":
    folder, only = Path(sys.argv[1]), set(sys.argv[2:])
    OUT.mkdir(exist_ok=True)
    for f in sorted(folder.glob("*.png")):
        if f.stem not in BIRDS:
            sys.exit(f"{f.name}: no such bird")
        if not only or f.stem in only:
            print(f.stem, "%dx%d %d KB" % convert(f, OUT / f"{f.stem}.webp"))
