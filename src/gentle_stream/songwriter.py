"""Another song of the same mood, written by the engine: what `next` plays, and what plays when a model asked for new
music leaves the score out. No model call: it takes a moment.

It keeps what makes the mood (genre, mode, energy, colours, how busy the melody and how rich the chords are) and draws
the rest anew, away from the song it follows: form, chord lines and how fast they move, a new motif developed into
phrases of another length, bass, drums and the way the chords are played. Deterministic per random generator.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .song import Song

if TYPE_CHECKING:
    from .style import Style

FORMS = (
    ("intro A 4 .3 cl", "theme A 8 .5 cbdl", "answer B 8 .65 cbdl", "theme A 8 .55 cbdl", "bridge C 4 .3 cl",
     "answer B 8 .75 cbdl", "outro A 4 .35 cbl"),
    ("theme A 8 .45 cbl", "theme A 8 .6 cbdl", "lift B 8 .7 cbdl", "rest C 4 .3 cb", "lift B 8 .8 cbdl", "end A 4 .4 cbl"),
    ("intro B 2 .25 c", "verse A 8 .5 cbdl", "hook B 4 .7 cbdl", "verse A 8 .55 cbdl", "hook B 4 .75 cbdl",
     "bridge C 8 .4 cbl", "hook B 8 .8 cbdl", "outro A 2 .3 cl"),
    ("open C 4 .3 cb", "song A 12 .55 cbdl", "middle B 8 .7 cbdl", "song A 12 .6 cbdl", "close C 4 .3 cbl"),
    ("beat A 2 .45 bd", "groove A 8 .55 cbd", "theme A 8 .6 cbdl", "turn B 4 .7 cbdl", "theme A 8 .65 cbdl",
     "turn B 4 .8 cbdl", "air C 4 .25 cl", "theme A 8 .7 cbdl"),
    ("line B 4 .3 cl", "first A 4 .5 cbdl", "second B 4 .6 cbdl", "first A 4 .5 cbdl", "third C 8 .7 cbdl",
     "second B 8 .65 cbdl", "first A 4 .4 cbl"),
)
# how long each of four chords lasts
CHORD_BEATS = ((4, 4, 4, 4), (8, 4, 2, 2), (6, 2, 4, 4), (4, 4, 6, 2), (2, 2, 4, 8), (8, 8, 8, 8), (2, 2, 2, 2), (6, 2, 6, 2))
TURNS = {"minor": ((4, 5, 3, 6), (2, 5, 1, 1), (6, 3, 4, 5)), "major": ((2, 5, 3, 6), (4, 3, 2, 5), (6, 2, 4, 5)),
         "dorian": ((4, 1, 2, 5), (3, 4, 1, 7)), "phrygian": ((6, 2, 1, 7), (3, 2, 7, 1)),
         "lydian": ((2, 7, 3, 6), (5, 2, 6, 3)), "mixolydian": ((4, 1, 7, 5), (6, 4, 7, 1))}
# one bar of a melody: lengths, r for a rest
CELLS = ("1.5 .5 1 r1", "r.5 .5 .5 1.5 r1", "2 r1 .5 .5", ".5 .5 1 2", "1 1 .5 1.5", "2.5 .5 r1", "r1 1 1 1", ".75 .75 .5 1 r1",
         "r.5 1 .5 1 r1", ".5 1 .5 r1 1", "1 .5 .5 r.5 1.5", "r2 .5 .5 1", ".25 .25 .5 1 r1 1", "1.5 1.5 1", "r1.5 .5 2",
         ".5 .5 .5 .5 1 r1")
ENDS = ("2 r2", "1 r3", "r.5 1.5 r2", ".5 2 r1.5")
# phrases, bar by bar: the motif (m), its sequence (s), another bar (n), and the end (e)
PHRASES = ("me", "mse", "mnse", "msme", "mnme", "mmne", "mnsemnne")
CONTOURS = ((1, 1, -1), (-1, -1, 1), (2, -1, -1), (-1, 1, 1), (3, -1, -1), (-2, 1, 1), (0, 1, -1), (4, -1, -2))
BASSES = ("1:3 5:1", "1:1.5 1:.5 5:1.5 a:.5", "1:2 r:1 5:.5 a:.5", "1:.75 1:.75 5:.5 r:1 8:.5 a:.5", "1:4",
          "r:.5 1:1 5:.5 1:1.5 a:.5", "1:1 8:.5 5:.5 r:.5 5:.5 3:.5 a:.5", "1:2.5 5:1.5 1:1.5 r:1 3:.5 5:1",
          "1:1 3:1 5:1 a:1", "1:.5 r:1 1:.5 5:.5 r:1 a:.5")
COMPS = ("block", "strum x.....x...x.....", "strum x...x.x.", "broken", "up x.x.x.x.x.x.x.x.", "down x..x..x..x..x.x.",
         "stabs", "stabs ..x...x...x..x..", "pad", "block x.....x.........", "up xxx.xxx.xxx.xxx.", "block ..x.....x..x....")
DRUMS = ({"kick": "X.....x.x.......", "snare": "....X.......X..o", "hat": "x.o.x.o.x.o.x.oo"},
         {"kick": "X..x......x.....", "rim": "....x.......x...", "shaker": "xoxoxoxoxoxoxoxo"},
         {"kick": "X.......x..x....", "snare": "........X.......", "hat": "x...x...x...x.o."},
         {"kick": "X...x...X...x...", "rim": "....x..x....x...", "hat": "..x...x...x...x."},
         {"conga": "x..o..x...x.o...", "shaker": "..x...x...x...x."},
         {"kick": "X.....X...x.", "snare": "...x.....X..", "hat": "xooxooxooxoo"},
         {"kick": "X..x..x...x..o..X..x......x..x..", "snare": "....X..o....X.......X..o.o..X...",
          "hat": "x.x.x.x.x.x.x.xxx.x.x.xxx.x.x.x."})


def _pick(rng: np.random.Generator, options, avoid=()):
    left = [x for x in options if x not in avoid] or list(options)
    return left[int(rng.integers(len(left)))]


def write_song(style: Style, rng: np.random.Generator) -> Song:
    """A new song for `style`, away from the one it carries, if any."""
    from .genres import get
    from .style import PROGRESSIONS

    old = style.song
    parts = old.parts if old else ()
    colours = [c.colour for p in parts for c in p.chords] or ["7", "9", "7", ""]
    lines = [p.degrees[:4] for p in parts] or [style.progression[:4]]
    names = "ABC"[:3 if rng.random() < 0.6 else 2]
    form = _pick(rng, FORMS, [f for f in FORMS if old and [r.split()[2] for r in f] == [str(s.bars) for s in old.form]])
    busy = _busy(old)
    cells = [c for c in CELLS if abs(sum("r" not in x for x in c.split()) - busy) <= 1.5] or CELLS
    used = {"cells": [], "beats": [], "phrases": [_phrase_bars(p) for p in parts]}
    grooves = [{"groove": g} for g in get(style.genre).grooves if g != "six-eight"]
    played = [{**dict(p.drums), **({"groove": p.groove} if p.groove else {})} for p in parts]
    drums = _pick(rng, [*grooves, *DRUMS], played)
    data: dict = {"form": _energies(form, old, names)}
    for name in names:
        degrees = _pick(rng, (*PROGRESSIONS[style.mode], *TURNS[style.mode]), lines)
        beats = _pick(rng, CHORD_BEATS, used["beats"])
        lines.append(degrees); used["beats"].append(beats)
        chords = []
        for degree, length in zip(degrees, beats):
            colour = _pick(rng, colours)
            chords.append(f"{degree}{'-' + colour if colour and colour != 'dom' else ''}:{length}")
        if name != "A" and degrees[-1] == 5 and style.mode in ("minor", "dorian"):
            chords[-1] = f"5-dom:{beats[-1]}"
        part = {"chords": " ".join(chords), "melody": _melody(rng, cells, used, name),
                "register": _pick(rng, ("low", "mid", "high") if name == "C" else ("mid", "mid", "high", "low")),
                "comp": _pick(rng, COMPS, [f"{p.comp} {p.hits}".strip() for p in parts] + [data[n]["comp"] for n in data
                                                                                      if n != "form"])}
        if not parts or any(p.bass for p in parts):          # a score without its own bass or drums uses the genre's
            part["bass"] = _pick(rng, BASSES, [" ".join(f"{s}:{b:g}" for s, b in p.bass) for p in parts])
        if not parts or any(played):
            part |= drums if name != "C" or rng.random() < 0.5 else _pick(rng, DRUMS, played)
        data[name] = part
    return Song.from_dict(data)


def _phrase_bars(part) -> int:
    return round(sum(b for _, b in part.melody) / 4)


def _busy(song: Song | None) -> float:
    """Melody notes per bar of `song`, within what the cells offer."""
    notes = [s for p in song.parts for s, _ in p.melody if s is not None] if song else []
    bars = sum(_phrase_bars(p) for p in song.parts) if song else 0
    return min(4.5, max(2.0, len(notes) / bars)) if bars else 3.0


def _energies(form, old: Song | None, names: str) -> list[str]:
    """The form's rows, around the energy of the old song and without the drums it did not have."""
    rows = [row.split() for row in form]
    shift, drums = 0.0, True
    if old:
        bars = sum(int(r[2]) for r in rows)
        shift = sum(s.energy * s.bars for s in old.form) / old.bars - sum(float(r[3]) * int(r[2]) for r in rows) / bars
        drums = any("d" in s.layers for s in old.form)
    return [f"{n} {p if p in names else 'B'} {b} {min(1, max(.15, float(e) + shift)):.2f} "
            f"{ls if drums else ls.replace('d', '')}" for n, p, b, e, ls in rows]


def _melody(rng: np.random.Generator, cells, used: dict, name: str) -> str:
    """A phrase from one motif: stated, answered or sequenced, and closed on a long note with room to breathe."""
    plan = _pick(rng, PHRASES, [p for p in PHRASES if len(p) in used["phrases"]])
    used["phrases"].append(len(plan))
    contour = _pick(rng, CONTOURS)
    motif_cell, other_cell = _pick(rng, cells, used["cells"]), _pick(rng, cells, used["cells"])
    used["cells"] += [motif_cell, other_cell]
    start = int(rng.choice([1, 3, 5, 5, 6] if name == "A" else [3, 5, 6, 8]))

    def line(cell, step, moves):
        out, i = [], 0
        for x in cell.split():
            if x.startswith("r"):
                out.append(("r", x[1:]))
                continue
            out.append((step, x))
            step = int(np.clip(step + moves[i % len(moves)], -2, 11)); i += 1
        return out

    motif = line(motif_cell, start, contour)
    shift = int(rng.choice([-1, 1, -2, 2]))
    other = line(other_cell, start + int(rng.choice([1, 2, -2])), tuple(-m for m in contour))
    out = []
    for i, bar in enumerate(plan):
        if bar == "e":
            last = next(s for s, _ in reversed(out) if s != "r")
            goal = min((1, 3, 5, 8, 10) if i + 1 == len(plan) else (2, 5, 7), key=lambda s: abs(s - last))
            end = [("r", x[1:]) if x.startswith("r") else (goal, x) for x in _pick(rng, ENDS).split()]
            out += end if len(end) < 3 or end[0][0] == "r" else [(goal + 1, end[0][1]), *end[1:]]
        else:
            out += {"m": motif, "n": other, "s": [(s if s == "r" else s + shift, x) for s, x in motif]}[bar]
    return " ".join(f"{s}:{x}" for s, x in out)
