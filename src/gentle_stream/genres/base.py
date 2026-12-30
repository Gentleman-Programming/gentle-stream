"""The genre plugin interface.

The composer (`composer.Composer`) decides WHAT plays in every bar: song form, harmony, melody, counter-melody and
bass line, shared by every genre. A `Genre` decides how it sounds: which voices play each part (procedural, or
FluidR3_GM programs and drum kits when the samples backend is available), the rhythmic treatment of the chords
(sustained, comped, arpeggiated, strummed...), the drum pattern for each section's energy, and the master chain.
It also describes itself to the language model (description, tempo and mode hints, what the four shared
`Style.chords`/`Style.lead` names mean in it).

A genre is a stateless singleton; everything chosen for one piece lives on its `Piece`. The engine calls, per piece,
`instruments` then `start`, and per bar `schedule` then `master`. A moment (a finite piece, see `moments`) also cues
`roll` (the bar before a hit), `impact` (the hit and the final chord) and `stinger` (the final chord, instead of
`schedule`); their defaults work for every genre: a procedural noise riser and snare roll, a procedural boom and crash,
and the final bar scheduled as usual. Output must be deterministic per seed: draw
randomness only from `piece.rng` (the audio generator, also used by the master chain) and never from a global one.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from ..synth import bp, hp, lp

if TYPE_CHECKING:
    from ..arranger import Hit
    from ..composer import BarPlan, Chord
    from ..samples import SampleInstruments
    from ..style import Style


ROLL_GAIN = 0.16     # default riser and snare roll, against the genres' own levels
IMPACT_GAIN = 0.55   # default boom and crash at energy 1


def riser(seconds: float, sr: int, rng: np.random.Generator) -> np.ndarray:
    """White noise whose band climbs and swells over `seconds`, ending at full level."""
    n = int(seconds * sr); t = np.arange(n) / sr
    w = rng.standard_normal(n)
    k = 8
    parts = np.array_split(np.arange(n), k)
    x = np.zeros(n)
    for i, idx in enumerate(parts):   # the band steps up; a short overlap would only smear it
        lo = 300 * 2 ** (4.5 * i / k)
        x[idx] = bp(w, lo, min(lo * 4, 0.45 * sr), sr)[idx]
    return x * (t / seconds) ** 2.5 * 2.5


def snare(sr: int, rng: np.random.Generator) -> np.ndarray:
    n = int(0.18 * sr); t = np.arange(n) / sr
    return (bp(rng.standard_normal(n), 1200, 8000, sr) * np.exp(-t * 28)
            + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 40) * 0.5)


def boom(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A trailer impact: a sub drop, a low thud of noise and a long crash."""
    n = int(3.0 * sr); t = np.arange(n) / sr
    f = 32 + 50 * np.exp(-t * 6)
    sub = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 1.6)
    w = rng.standard_normal(n)
    thud = lp(w, 250, sr) * np.exp(-t * 14) * 1.5
    crash = (hp(w, 4000, sr) + 0.4 * bp(w, 800, 4000, sr)) * np.exp(-t * 1.4) * 0.35
    return (sub + thud + crash) * np.minimum(1, t / 0.001)


@dataclass(frozen=True)
class Master:
    """Master-chain settings for a bar. Changes between bars are smoothed by the engine (no clicks)."""

    space: float      # 0-1: size of the convolution reverb's impulse response
    reverb: float     # convolution reverb send gain
    room: float       # early-reflection room gain
    vinyl: float      # 0-1: vinyl crackle and hiss (0 = clean)
    wow: float        # 0-1: tape wow and flutter depth (0 = steady pitch, 1 = lo-fi tape)
    tone: int         # master low-pass cutoff in Hz (200-20000)
    drive: float      # final tape saturation drive (the output never exceeds 0.9)
    threshold: float = -20.0   # bus compressor threshold, dB
    ratio: float = 2.5         # bus compressor ratio


@dataclass(frozen=True)
class Groove:
    """A named rhythmic base of a genre: where the drums, the bass and the chords fall, and how they sit on the beat.

    `drums`, `bass` and `chords` hold one entry per bar and repeat (counted from the start of each section). Beats
    are 0-based quarter notes with the swing left out: `at` adds it. A velocity under GHOST marks a ghost note or an
    ornament, which only the full sections play. The genre owns the voices; the notes stay the composer's."""

    description: str                                            # one line, for the language model and the listener
    drums: tuple[dict[str, tuple[tuple[float, float], ...]], ...]        # voice -> (beat, velocity)
    bass: tuple[tuple[tuple[float, float, str, float], ...], ...]        # (beat, length, "root"/"fifth"/"approach", vel.)
    chords: tuple[tuple[tuple[float, float, float], ...], ...]           # (beat, length, velocity)
    grid: float = 0.25                                          # the subdivision that swings: 0.25 16ths, 0.5 8ths
    swing: float = 0.0                                          # beats its off-beats are delayed at the usual swing
    late: dict[str, float] = field(default_factory=dict)        # voice -> beats it drags behind (laid back)

    GHOST = 0.5

    def at(self, beat: float, swing: float, voice: str = "") -> float:
        """Where `beat` falls: off-beats of the grid are delayed, up to a full triplet shuffle. `swing` is
        `Style.swing`, whose usual 0.1 plays the groove as written."""
        step = beat / self.grid
        off = abs(step - round(step)) < 1e-6 and round(step) % 2
        delay = min(self.grid / 3, self.swing * (0.5 + 5 * swing)) if off else 0.0
        return beat + delay + self.late.get(voice, 0.0)


class Piece:
    """One piece as a genre sees it: the style, the voices, the audio generator and the scheduling surface."""

    def __init__(self, style: Style, rng: np.random.Generator, inst: Any, ton: int, sr: int, acc: np.ndarray):
        self.style, self.rng, self.inst, self.ton, self.sr = style, rng, inst, ton, sr
        self.center = ton + 19          # mean pitch of the last chord voicing (see `voice`)
        self.state: dict[str, Any] = {}  # the genre's own per-piece choices (patterns, voicing...), set in `start`
        self._acc = acc

    def add(self, sig: np.ndarray, t: float, pan: float = 0.0, g: float = 1.0) -> None:
        """Mix mono `sig` at `t` seconds from the start of the current bar; its tail rings into later bars."""
        i = int(t * self.sr)
        if i < 0 or i >= len(self._acc):
            return
        j = min(len(self._acc), i + len(sig)); s = sig[:j - i] * g
        self._acc[i:j, 0] += s * np.sqrt(0.5 * (1 - pan))
        self._acc[i:j, 1] += s * np.sqrt(0.5 * (1 + pan))

    def voice(self, iv: list[int]) -> list[int]:
        """Upper chord tones (no root) placed closest to the previous voicing: smooth voice leading."""
        out = []
        for x in iv[1:]:
            m = self.ton + 12 + x
            while m - self.center > 6:
                m -= 12
            while self.center - m > 6:
                m += 12
            out.append(m)
        return sorted(set(out))


SONG_CENTER = 61   # where the chords of a written song sit: over the bass, under the melody


def song_voicing(piece: Piece, chord: Chord) -> list[int]:
    """`chord` voice-led around SONG_CENTER, which it never drifts far from."""
    vc = piece.voice(list(chord.tones))
    piece.center = 0.5 * float(np.mean(vc)) + 0.5 * SONG_CENTER
    return vc


def song_chords(plan: BarPlan, voicing: Callable[[Chord], list[int]]) -> Iterator[tuple[Hit, list[int]]]:
    """Every time a written song plays the chords of this bar, and the notes: the voicing without what clashes with the
    melody, or one of its voices in an arpeggio."""
    chord, vc = None, []
    for hit in plan.song.comp:
        wanted = plan.passing if plan.passing is not None and hit.beat >= 2 else plan.chord
        if wanted is not chord:
            chord, vc = wanted, plan.song.clear(voicing(wanted), hit.beat)
        if hit.voice is None:
            yield hit, vc
        else:
            octave, i = divmod(hit.voice, len(vc))
            yield hit, [vc[i] + 12 * octave]


class Genre:
    """Base class for genres. Subclasses set the class attributes and implement `instruments`, `schedule` and
    `master`; `start` and `chord` are optional hooks."""

    name: str = ""
    description: str = ""                       # one line, shown to the language model
    bpm: tuple[int, int] = (60, 90)             # typical tempo range (inside Style's 50-140)
    modes: tuple[str, ...] = ("minor",)         # modes that suit the genre, most typical first
    voices: dict[str, str] = {}                 # Style.chords/lead name -> what it sounds like in this genre
    grooves: dict[str, Groove] = {}             # Style.groove name -> rhythmic base; a style without one keeps the
                                                # genre's own patterns, so a genre can add grooves at any time
    lead_rate: int = 8                          # the most melody notes per bar a written song gets (`arranger`)
    plays_song: str = "melody, harmony and form"   # what the genre plays of one, for the language model

    def instruments(self, rng: np.random.Generator, sr: int, sampled: SampleInstruments | None) -> Any:
        """The voices for a new piece: any object `schedule` knows how to play. `sampled` is the engine's shared
        FluidR3_GM instrument set (its `play`/`hit` render any GM program or drum kit), or None (procedural)."""
        raise NotImplementedError

    def start(self, piece: Piece) -> None:
        """Per-piece choices (drum pattern, arpeggio shape...) into `piece.state`, drawn from `piece.rng`."""

    def chord(self, chord: Chord, scale: tuple[int, ...]) -> Chord:
        """Harmony hook: reshape each diatonic chord the composer builds (e.g. add extensions). The melody and
        counter-melody snap to the first four tones, so prefer voicing changes in `schedule`. Must not use
        randomness."""
        return chord

    def schedule(self, piece: Piece, plan: BarPlan) -> None:
        """Schedule one bar with `piece.add` (a written song leaves its own rhythm in `plan.song`, for the genres that
        play it, and its section's length in `plan.bars`): chords, bass, drums (when "drums" in plan.layers), lead (when
        "lead" in plan.layers) and counter (when "counter" in plan.layers). Times are seconds from the bar start;
        a beat is 60 / piece.style.bpm seconds. Melody, counter and bass notes are MIDI numbers that already
        include plan.key_offset; chord tones are semitones above `piece.ton` and do not (add it, then `voice`)."""
        raise NotImplementedError

    # ------------------------------------------------------------ moments (finite pieces)
    def roll(self, piece: Piece, plan: BarPlan) -> None:
        """The bar before a hit (cue "roll"), on top of `schedule`: a riser and a snare roll that speeds up and
        swells into the next downbeat."""
        B = 60 / piece.style.bpm
        piece.add(riser(4 * B, piece.sr, piece.rng), 0.0, 0.0, ROLL_GAIN)
        beats = [i / 2 for i in range(4)] + [2 + i / 4 for i in range(4)] + [3 + i / 8 for i in range(8)]
        for b in beats:
            piece.add(snare(piece.sr, piece.rng), b * B, 0.15, ROLL_GAIN * (0.25 + 0.75 * b / 4))

    def impact(self, piece: Piece, plan: BarPlan) -> None:
        """The hit and the final chord (cues "hit" and "stinger"), on their downbeat; scaled by the energy squared."""
        piece.add(boom(piece.sr, piece.rng), 0.0, 0.0, IMPACT_GAIN * plan.energy ** 2)

    def stinger(self, piece: Piece, plan: BarPlan) -> None:
        """The final chord of a moment (cue "stinger": the tonic, a held root, no drums or lead); it rings out."""
        self.schedule(piece, plan)

    def master(self, style: Style) -> Master:
        """Master-chain settings for `style` (called every bar; keep it cheap and deterministic)."""
        raise NotImplementedError
