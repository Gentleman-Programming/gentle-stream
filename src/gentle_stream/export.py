"""Export a piece to a WAV file: rendered offline from its style and seed, never recorded from the device.

A piece is endless while it streams; the file holds its song form once (`PIECE_BARS`), exactly the notes the stream
plays, and then its tail: the last notes and the reverb ring out and fade to silence.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .composer import PIECE_BARS
from .engine import Engine
from .library import LibraryError
from .moments import write_wav
from .style import Style

TAIL_SECONDS = 5.0
FADE_SECONDS = 4.0   # the end of the tail, so the vinyl noise fades out too


@dataclass(frozen=True)
class Rendered:
    audio: np.ndarray   # float32 stereo, (n, 2)
    sr: int


def render(style: Style, seed: int) -> Rendered:
    engine = Engine(style)
    engine.queue_style(style, seed)
    chunks = [engine.render_bar() for _ in range(PIECE_BARS)]
    n, sr = sum(map(len, chunks)) + int(TAIL_SECONDS * engine.sr), engine.sr
    while sum(map(len, chunks)) < n:
        chunks.append(engine.render_tail())
    x = np.concatenate(chunks)[:n]
    fade = int(FADE_SECONDS * sr)
    x[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade, dtype=np.float32))[:, None] ** 2
    x[-1] = 0
    return Rendered(x, sr)


def export(path: Path, style: Style, seed: int, overwrite: bool = False) -> float:
    """Write the piece to `path` and return its seconds. The file appears whole or not at all; one that exists is
    replaced only with `overwrite`."""
    def check() -> None:
        if not overwrite and os.path.lexists(path):
            raise LibraryError("exists", "the file already exists",
                               f"{path} already exists (add --force to replace it)")

    check()
    if not path.parent.is_dir():   # before the long render
        raise _unwritable(path, "no such directory")
    piece = render(style, seed)
    tmp = path.with_name(f".{path.name}-{os.getpid()}.tmp")
    try:
        write_wav(tmp, piece)
        check()
        os.replace(tmp, path)
    except OSError as e:
        raise _unwritable(path, e.strerror or str(e)) from e
    finally:
        tmp.unlink(missing_ok=True)
    return len(piece.audio) / piece.sr


def _unwritable(path: Path, reason: str) -> LibraryError:
    return LibraryError("unavailable", "the file cannot be written", f"cannot write {path}: {reason}")
