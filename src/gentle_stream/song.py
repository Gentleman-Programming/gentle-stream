"""The score of a song: what the model writes when a request asks for new music, and the engine plays.

A `Song` is a form (ordered sections) over one to three parts. A part holds a chord line with its own harmonic rhythm,
an original melody in scale steps, a bass figure, a drum pattern and the way the chords are played. `Song.from_dict`
reads untrusted data in the compact notation the model answers with, and never fails: what cannot be read is left out,
and the arranger (`arranger`) plays the shared composer's version of just that. `to_dict` writes the same notation back,
so a stored score reads as the same `Song`:

    {"form": ["intro A 4 .3 cl", "verse A 8 .5 cbdl", ...],          name, part, bars, energy, layers
     "A": {"chords": "1-9:4 4-7/3:2 5-dom:2",                         degree-colour/bass:beats
           "melody": "5:1 6:.5 r:.5 8:2", "register": "mid",          step:beats, r rests
           "bass": "1:1.5 r:.5 5:1 a:1",                              chord tone:beats, a approaches the next chord
           "comp": "strum x..x..x.",                                  how the chords are played, and where
           "kick": "x.....x.", "snare": "..x...x.", "hat": "x.x.x.x.", or "groove": "bossa"},
     "B": {...}}

Everything is 4/4: a bar is four beats.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

PARTS = ("A", "B", "C")
LAYERS = {"c": "chords", "b": "bass", "d": "drums", "l": "lead"}
COLOURS = {"": "", "triad": "", "3": "", "7": "7", "maj7": "7", "m7": "7", "9": "9", "maj9": "9", "m9": "9", "sus": "sus",
           "sus4": "sus", "sus2": "sus", "7sus": "sus", "add9": "add9", "add": "add9", "2": "add9", "6": "", "dom": "dom",
           "dom7": "dom", "dom9": "dom"}
COMPS = ("block", "strum", "up", "down", "broken", "stabs", "pad")
REGISTERS = ("low", "mid", "high")
VOICES = ("kick", "snare", "rim", "hat", "shaker", "conga")
GRIDS = (8, 12, 16, 24, 32)               # steps of a pattern: 8ths, triplets or 16ths, over one bar or two (24, 32)
SECTIONS, SECTION_BARS, SONG_BARS = 12, 16, (8, 96)
PHRASE_BARS, CHORD_BARS, NOTES = 8, 8, 64
STEPS = (-7, 15)                          # melody steps: 1 is the tonic, 8 the one above, 0 the note below 1

_CHORD = re.compile(r"([1-7])(?:[-_ ]?\(?([a-z0-9]*)\)?)?(?:/([1357]))?$")


def _number(text) -> float | None:
    """A number or a fraction, like 1.5, .5 or 1/3."""
    try:
        top, _, bottom = str(text).partition("/")
        x = float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return x if math.isfinite(x) else None


def _beats(text) -> float | None:
    """A length on the 16th and triplet grids, or None."""
    x = _number(text)
    return None if x is None or not 0.1 < x <= 32 else max(3, round(x * 12)) / 12


def _show(x: float) -> str:
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _tokens(text) -> list[tuple[str, float]]:
    """(symbol, beats) of a line like "1:4 r:.5"; what is not one is skipped, a symbol without a length lasts a beat."""
    if isinstance(text, (list, tuple)):
        text = " ".join(str(x) for x in text)
    if not isinstance(text, str):
        return []
    out = []
    for token in re.split(r"[\s,|]+", text.lower()):
        symbol, colon, length = token.partition(":")
        beats = _beats(length) if colon else 1.0
        if symbol and beats is not None:
            out.append((symbol, beats))
    return out


@dataclass(frozen=True)
class SongChord:
    degree: int     # 1-7, a triad of the key unless `colour` says more
    colour: str     # "" triad, 7, 9, sus, add9, or dom (a major chord with a minor seventh)
    bass: int       # the chord tone in the bass: 1, 3, 5 or 7
    beats: int      # an even number: chords change on beats 1 and 3

    def __str__(self) -> str:
        return (f"{self.degree}{'-' + self.colour if self.colour else ''}{f'/{self.bass}' if self.bass != 1 else ''}"
                f":{self.beats}")


@dataclass(frozen=True)
class Part:
    name: str
    chords: tuple[SongChord, ...] = ()
    melody: tuple[tuple[int | None, float], ...] = ()    # (step, beats) one after another; None rests
    register: str = "mid"
    bass: tuple[tuple[str, float], ...] = ()             # (chord tone "1" "3" "5" "7" "8", "a" approach or "r", beats)
    comp: str = ""                                       # one of COMPS, or empty: the genre's own way
    hits: str = ""                                       # the grid where the chords are played, or empty
    drums: tuple[tuple[str, str], ...] = ()              # (voice, grid): X accent, x hit, o ghost, . nothing
    groove: str = ""                                     # or one of the genre's grooves

    @property
    def degrees(self) -> tuple[int, ...]:
        return tuple(c.degree for c in self.chords)

    def to_dict(self) -> dict:
        out = {"chords": " ".join(map(str, self.chords)), "register": self.register if self.melody else "",
               "melody": " ".join(f"{'r' if s is None else s}:{_show(b)}" for s, b in self.melody),
               "bass": " ".join(f"{s}:{_show(b)}" for s, b in self.bass),
               "comp": f"{self.comp} {self.hits}".strip(), "groove": self.groove, **dict(self.drums)}
        return {k: v for k, v in out.items() if v}


@dataclass(frozen=True)
class SongSection:
    name: str
    part: str
    bars: int
    energy: float
    layers: str   # letters of LAYERS, in its order

    def __str__(self) -> str:
        return f"{self.name} {self.part} {self.bars} {_show(self.energy)} {self.layers}"


@dataclass(frozen=True)
class Song:
    form: tuple[SongSection, ...]
    parts: tuple[Part, ...]

    @property
    def bars(self) -> int:
        """The bars of the whole form, once."""
        return sum(s.bars for s in self.form)

    def part(self, name: str) -> Part:
        return next((p for p in self.parts if p.name == name), self.parts[0])

    def to_dict(self) -> dict:
        return {"form": [str(s) for s in self.form], **{p.name: p.to_dict() for p in self.parts}}

    @classmethod
    def from_dict(cls, data) -> Song | None:
        """The playable score in untrusted `data`, or None when it holds neither a chord line nor a melody."""
        if not isinstance(data, dict):
            return None
        source = data["parts"] if isinstance(data.get("parts"), dict) else data
        parts = tuple(p for name in PARTS if (p := _part(name, source.get(name, source.get(name.lower())))))
        if not any(p.chords or p.melody for p in parts):
            return None
        return cls(_form(data.get("form"), tuple(p.name for p in parts)), parts)


# ---------------------------------------------------------------- reading
def _part(name: str, data) -> Part | None:
    if not isinstance(data, dict):
        return None
    comp, hits = _comp(data.get("comp"))
    drums = data["drums"] if isinstance(data.get("drums"), dict) else data
    register = str(data.get("register", "")).strip().lower()
    groove = data.get("groove", data.get("drums"))
    melody = _melody(data.get("melody"))
    part = Part(name, _chords(data.get("chords")), melody,
                register if melody and register in REGISTERS else "mid", _bass(data.get("bass")), comp, hits,
                tuple((v, g) for v in VOICES if (g := _grid(drums.get(v)))),
                _groove(groove))
    return part if part.chords or part.melody or part.bass or part.drums else None


def _groove(value) -> str:
    from .genres import REGISTRY   # imported late, like style.genre_names

    name = value.strip().lower() if isinstance(value, str) else ""
    return name if any(name in g.grooves for g in REGISTRY.values()) else ""


def _chords(text) -> tuple[SongChord, ...]:
    """The chord line, changing on beats 1 and 3 and lasting whole bars."""
    out, end, at = [], 0.0, 0
    for symbol, beats in _tokens(text):
        m = _CHORD.match(symbol)
        if m is None:
            continue
        end += beats
        stop = 2 * int(end / 2 + 0.5)      # the nearest beat 1 or 3, so an odd length never shifts the ones after it
        if stop <= at:
            continue
        if stop > 4 * CHORD_BARS:
            break
        out.append(SongChord(int(m[1]), COLOURS.get(m[2] or "", ""), int(m[3] or 1), stop - at))
        at = stop
    if at % 4:
        last = out.pop()
        out.append(SongChord(last.degree, last.colour, last.bass, last.beats + 2))
    return tuple(out)


def _melody(text) -> tuple[tuple[int | None, float], ...]:
    """The phrase as (step, beats), padded with a rest to whole bars; empty without at least three notes."""
    out, total = [], 0.0
    for symbol, beats in _tokens(text):
        if symbol in ("r", "-", "x", "rest"):
            step = None
        elif re.fullmatch(r"[+-]?\d+", symbol):
            step = min(STEPS[1], max(STEPS[0], int(symbol)))
        else:
            continue
        beats = min(beats, 4 * PHRASE_BARS - total)
        if beats < 0.24 or len(out) >= NOTES:
            break
        if step is None and out and out[-1][0] is None:
            out[-1] = (None, out[-1][1] + beats)
        else:
            out.append((step, beats))
        total += beats
    if sum(s is not None for s, _ in out) < 3:
        return ()
    if (rest := -total % 4) > 0.2 and rest < 3.99:
        last = out[-1]
        out[-1:] = [(None, last[1] + rest)] if last[0] is None else [last, (None, rest)]
    return tuple((s, round(b * 12) / 12) for s, b in out)


def _bass(text) -> tuple[tuple[str, float], ...]:
    """A one or two bar figure, padded with a rest; empty without a note."""
    out, total = [], 0.0
    for symbol, beats in _tokens(text):
        symbol = {"-": "r", "rest": "r", "0": "r", "approach": "a", "2": "3", "4": "5", "6": "5", "9": "8"}.get(symbol, symbol)
        beats = min(beats, 8 - total)
        if symbol not in ("1", "3", "5", "7", "8", "a", "r") or beats < 0.24:
            continue
        out.append((symbol, beats))
        total += beats
    if not any(s not in ("r", "a") for s, _ in out):
        return ()
    if (rest := -total % 4) > 0.2 and rest < 3.99:
        out.append(("r", rest))
    return tuple((s, round(b * 12) / 12) for s, b in out)


def _grid(text) -> str:
    """A pattern on one of GRIDS; an odd length is cut or filled to the nearest one. Empty when it plays nothing."""
    if not isinstance(text, str):
        return ""
    steps = re.sub(r"[^Xxo.\-_0-9]", "", text)
    steps = re.sub(r"[1-9]", "x", re.sub(r"[\-_0]", ".", steps))
    if not steps.strip("."):
        return ""
    if len(steps) == 4:                    # one step per beat
        steps = "".join(s + "." for s in steps)
    size = min(GRIDS, key=lambda n: (abs(n - len(steps)), n))
    return steps[:size].ljust(size, ".")


def _comp(value) -> tuple[str, str]:
    words = value.split() if isinstance(value, str) else [str(x) for x in value] if isinstance(value, list) else []
    words = [w for w in words if w]
    kind = words[0].lower() if words else ""
    kind = {"arp": "up", "arpeggio": "up", "sustained": "pad", "offbeat": "stabs"}.get(kind, kind)
    if kind in COMPS:
        return kind, _grid("".join(words[1:]))
    return ("strum", grid) if len(kind) >= 8 and (grid := _grid("".join(words))) else ("", "")   # only where, not how


def _section(value, parts: tuple[str, ...]) -> SongSection | None:
    if isinstance(value, dict):
        value = [value.get(k) for k in ("name", "part", "bars", "energy", "layers")]
    words = value.split() if isinstance(value, str) else [str(x) for x in value] if isinstance(value, list) else []
    name, part, bars, energy, layers = "", "", None, None, ""
    for word in words:
        x = _number(word)
        if x is not None:
            if bars is None and x >= 1:
                bars = min(SECTION_BARS, int(x))
            elif energy is None:
                energy = min(1.0, max(0.0, x))
        elif not part and word.upper() in PARTS and (name or word.isupper()):
            part = word.upper()
        elif not name:
            name = re.sub(r"[^\w'-]", "", word)[:16]
        elif not layers and set(word.lower()) <= set(LAYERS):
            layers = word.lower()
    if bars is None:
        return None
    layers = "".join(x for x in LAYERS if x in (layers or "cbdl"))
    if "c" not in layers and "b" not in layers:      # a section is never a bare line or bare drums
        layers = "c" + layers
    if "l" not in layers:                            # nobody waits a minute for the melody
        bars = min(bars, 8)
    return SongSection(name or "section", part if part in parts else parts[0], bars,
                       round(0.5 if energy is None else energy, 2), layers)


def _form(value, parts: tuple[str, ...]) -> tuple[SongSection, ...]:
    """The sections that can be read, within bounds; without a usable form, one built from the parts."""
    out, total = [], 0
    for item in value if isinstance(value, list) else re.split(r"[;,|\n]+", value) if isinstance(value, str) else ():
        section = _section(item, parts)
        if section is None or total + section.bars > SONG_BARS[1] or len(out) >= SECTIONS:
            continue
        out.append(section)
        total += section.bars
    if total < SONG_BARS[0]:
        a, b = parts[0], parts[-1]
        out = [SongSection(*s) for s in (("intro", a, 4, .3, "cl"), ("first", a, 8, .5, "cbdl"),
                                         ("second", b, 8, .7, "cbdl"), ("first", a, 8, .55, "cbdl"),
                                         ("last", b, 8, .8, "cbdl"), ("outro", a, 4, .35, "cbl"))]
    if not any("l" in s.layers for s in out):         # the melody the score has is heard
        out = [SongSection(s.name, s.part, s.bars, s.energy, s.layers + "l") if i or len(out) == 1 else s for i, s in enumerate(out)]
    return tuple(out)
