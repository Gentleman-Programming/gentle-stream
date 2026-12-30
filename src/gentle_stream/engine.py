"""Real-time synthesis engine.

Renders one bar at a time: notes are scheduled into an accumulation buffer (their tails ring into later bars) and
the finished bar goes through a master chain whose filters and delay lines keep state between bars, so consecutive
bars join seamlessly and the stream can run forever.

What plays in each bar (song form, harmony, melody, counter-melody, bass line) comes from `composer.Composer`; how
it sounds comes from the style's genre (`genres`, lo-fi by default): its voices (procedural, or sampled once
`gentle-stream setup-samples` has installed the FluidR3_GM soundfont, `samples.SampleInstruments`, with the recorded
instruments of `recorded` in front of FluidR3_GM when they are installed too), its rhythmic
treatment and drum patterns, and its master-chain settings (convolution reverb, room, vinyl, tape wow, tone, bus
compressor from `mastering`, final tape saturation). Style changes and "next" requests are queued from any thread
and applied at the next bar boundary. A style queued with a seed plays that exact piece; a queued playlist plays each
of its pieces once through the song form (`piece_bars`), in order and around again. A style with a written song plays
that score (`arranger.SongComposer`); queued again with other parameters, it goes on from the same bar.

A moment (`moments`) passes a finite `form`: the bars carry cues the engine turns into the genre's `roll`, `impact`
and `stinger` hooks, and once the form is over ("end") nothing new is scheduled: the last chord and the reverb ring
out. Without a form the stream is exactly the endless one.
"""
from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import genres
from . import recorded as _recorded
from . import samples as _samples
from .arranger import SongComposer
from .composer import PIECE_BARS, Composer, Section
from .genres.base import Piece
from .genres.lofi import Instruments  # noqa: F401  (re-exported: the procedural lo-fi voices)
from .mastering import Compressor, ConvolutionReverb, procedural_ir, soft_clip
from .style import DEFAULT, KEYS, Style
from .synth import SR, StatefulFilter, _sos, bp, hp, lp, mtof  # noqa: F401  (re-exported)

IR_SEED = 1
RECENT = 4    # pieces a new song is told to differ from
RAMP = 0.05   # seconds over which a changed master gain glides to its new value


def piece_bars(style: Style) -> int:
    """The bars of a whole piece: its song form once."""
    return PIECE_BARS if style.song is None else style.song.bars


@lru_cache(maxsize=16)
def _ir(space_tenths: int, sr: int) -> np.ndarray:
    return procedural_ir(space_tenths / 10, sr, IR_SEED)


# ---------------------------------------------------------------- engine
class Engine:
    HEADROOM = 24.0  # seconds of scheduling buffer: longest bar plus the longest note tail

    def __init__(self, style: Style = DEFAULT, seed: int | None = None, sr: int = SR,
                 samples: bool | str | Path = True, form: tuple[Section, ...] | None = None):
        """`samples`: True uses the installed soundfont when FluidSynth is available, a path uses that soundfont,
        False keeps the procedural instruments. Anything unavailable falls back to procedural. Over the soundfont,
        the installed recorded library plays the programs and drums it covers (recorded -> FluidR3_GM -> procedural).
        `form`: a finite form for the first piece (a moment); None plays the endless form."""
        self.sr = sr
        sf2 = _samples.soundfont_path() if samples is True else (Path(samples) if samples else None)
        renderer = _samples.load_renderer(sf2, sr) if sf2 is not None else None
        if renderer is not None and (library := _recorded.load_library(sr=sr)) is not None:
            renderer = _recorded.Layered(renderer, library)
        self._sampled = _samples.SampleInstruments(renderer, np.random.default_rng(0), sr) if renderer else None
        self._lock = threading.Lock()
        self._pending_style: Style | None = None
        self._pending_seed: int | None = None
        self._pending_playlist: tuple[str, tuple[tuple[Style, int], ...]] | None = None
        self._pending_next = False
        self._pending_groove: str | None = None
        self.playlist: str | None = None   # the name of the playlist being played
        self._pieces: tuple[tuple[Style, int], ...] = ()
        self._piece_at = 0
        self._root_rng = np.random.default_rng(seed)
        self._acc = np.zeros((int(self.HEADROOM * sr), 2))
        self.samples_out = 0
        self.piece = 0
        # master chain state
        self._room_taps = ((.031, .28), (.057, .24), (.083, .2), (.127, .17), (.191, .13), (.263, .1), (.347, .07))
        self._room_hist = np.zeros((int(0.36 * sr), 2))
        self._room_lp = StatefulFilter(_sos("lowpass", 2600, 0, sr), 2)
        self._wow_hist = np.zeros((int(0.006 * sr), 2))
        self._crackle_hp = StatefulFilter(_sos("highpass", 1500, 0, sr), 2)
        self._hiss_lp = StatefulFilter(_sos("lowpass", 6000, 0, sr), 2)
        self._tone_cut = None
        self._tone_lp: StatefulFilter | None = None
        self._send_hp = StatefulFilter(_sos("highpass", 180, 0, sr), 2)
        self._ir_space: int | None = None
        self._reverb: ConvolutionReverb | None = None
        self._comp = Compressor(sr)
        self._last: dict[str, float] = {}   # master gains of the previous bar (see `_glide`)
        self.recent: tuple[str, ...] = ()   # the last pieces in a few words (`Style.brief`), oldest first
        self._start_piece(style, form)

    # ------------------------------------------------------------ control (any thread)
    def queue_style(self, style: Style, seed: int | None = None) -> None:
        """Play `style` from the next bar on: a new piece, or the one `seed` gives."""
        with self._lock:
            self._pending_style, self._pending_seed = style, seed
            self._pending_playlist, self._pending_next, self._pending_groove = None, False, None

    def queue_playlist(self, name: str, pieces: Iterable[tuple[Style, int]]) -> None:
        """Play each (style, seed) of `pieces` whole, in order and around again, from the next bar on."""
        with self._lock:
            self._pending_playlist = name, tuple(pieces)
            self._pending_style, self._pending_next, self._pending_groove = None, False, None

    def queue_next(self) -> None:
        """Start a new piece with the same mood (in a playlist, its next piece) from the next bar on."""
        with self._lock:
            if self._pending_style is None and self._pending_playlist is None:
                self._pending_next = True

    def queue_groove(self, groove: str) -> None:
        """Play the same piece on another of its genre's grooves from the next bar on."""
        with self._lock:
            self._pending_groove = groove

    @property
    def backend(self) -> str:
        return "procedural" if self._sampled is None else "samples"

    @property
    def bar_seconds(self) -> float:
        return 240.0 / self.style.bpm

    # ------------------------------------------------------------ piece setup
    def _start_piece(self, style: Style, form: tuple[Section, ...] | None = None, seed: int | None = None) -> None:
        self.style = style
        self.genre = genres.get(style.genre)
        self.seed = int(self._root_rng.integers(2 ** 31)) if seed is None else seed
        self.rng = np.random.default_rng(self.seed)
        self.inst = self.genre.instruments(self.rng, self.sr, self._sampled)
        self.piece += 1
        self.bar = 0
        ton = 48 + KEYS.index(style.key)
        self.ton = ton - 12 if ton > 54 else ton
        if style.song is not None and form is None:   # a moment has its own form: the shared composer fills it
            self.composer = SongComposer(style, self.seed, self.ton, self.genre.chord, self.genre.lead_rate)
        else:
            self.composer = Composer(style, self.seed, self.ton, self.genre.chord, form)
        self.recent = (*self.recent, style.brief())[-RECENT:]
        self.section = self.composer.plan(0).section
        self._piece = Piece(style, self.rng, self.inst, self.ton, self.sr, self._acc)
        self.genre.start(self._piece)

    def _adjust(self, style: Style) -> None:
        """The song playing with other parameters: the same notes, from the bar it was at."""
        bar, piece, recent = self.bar, self.piece, self.recent
        self._start_piece(style, seed=self.seed)
        self.bar, self.piece, self.recent = bar, piece, (*recent[:-1], self.recent[-1])

    # ------------------------------------------------------------ rendering
    def render_bar(self) -> np.ndarray:
        """Render the next bar as float32 stereo samples of shape (n, 2)."""
        with self._lock:
            style, seed, nxt = self._pending_style, self._pending_seed, self._pending_next
            playlist, groove = self._pending_playlist, self._pending_groove
            self._pending_style, self._pending_playlist, self._pending_next = None, None, False
            self._pending_groove = None
        if style is not None:
            self.playlist = None
            if seed is None and style.song is not None and style.song == self.style.song:
                self._adjust(style)
            else:
                self._start_piece(style, seed=seed)
        elif playlist is not None:
            self.playlist, self._pieces = playlist
            self._piece_at = 0
            self._start_piece(self._pieces[0][0], seed=self._pieces[0][1])
        elif self.playlist is not None and (nxt or self.bar >= piece_bars(self.style)):
            self._piece_at = (self._piece_at + 1) % len(self._pieces)
            style, seed = self._pieces[self._piece_at]
            self._start_piece(style, seed=seed)
        elif nxt:
            self._start_piece(self.style.variation(self._root_rng))
        if groove in self.genre.grooves:
            self.style = self._piece.style = replace(self.style, groove=groove)
        self._schedule_bar()
        return self._output_bar()

    def render_tail(self) -> np.ndarray:
        """Render one more bar with nothing new in it: what is still sounding rings out."""
        return self._output_bar()

    def _output_bar(self) -> np.ndarray:
        n = int(round(self.bar_seconds * self.sr))
        out = self._acc[:n].copy()
        self._acc[:-n] = self._acc[n:]
        self._acc[-n:] = 0
        out = self._master(out)
        self.bar += 1
        self.samples_out += n
        return out.astype(np.float32)

    def _schedule_bar(self) -> None:
        p = self.composer.plan(self.bar)
        self.section = p.section
        if p.cue == "end":   # a finished moment: the last chord and the reverb ring out
            return
        (self.genre.stinger if p.cue == "stinger" else self.genre.schedule)(self._piece, p)
        if p.cue == "roll":
            self.genre.roll(self._piece, p)
        elif p.cue in ("hit", "stinger"):
            self.genre.impact(self._piece, p)

    def _glide(self, name: str, value: float, n: int, span: int) -> np.ndarray | float:
        """`value`, or an (n, 1) ramp to it over the first `span` samples when it changed since the last bar."""
        prev = self._last.get(name, value)
        self._last[name] = value
        if prev == value:
            return value
        k = min(n, span)
        return np.concatenate([np.linspace(prev, value, k, endpoint=False), np.full(n - k, value)])[:, None]

    def _master(self, x: np.ndarray) -> np.ndarray:
        m, n, sr = self.genre.master(self.style), len(x), self.sr
        span = int(RAMP * sr)
        # convolution reverb send (the music only; the tail rings on across bars and style changes)
        space = int(round(m.space * 10))
        if space != self._ir_space:
            if self._reverb is None:
                self._reverb = ConvolutionReverb(_ir(space, sr))
            else:
                self._reverb.set_ir(_ir(space, sr))
            self._ir_space = space
        verb = self._reverb(self._send_hp(x)) * self._glide("reverb", m.reverb, n, span)
        # vinyl crackle and hiss
        if m.vinyl > 0:
            cr = np.zeros((n, 2))
            hits = self.rng.integers(0, n, (int(n / sr * 28 * m.vinyl) + 1, 2))
            cr[hits[:, 0], 0] = self.rng.uniform(-1, 1, len(hits))
            cr[hits[:, 1], 1] = self.rng.uniform(-1, 1, len(hits))
            x = x + (self._crackle_hp(cr) * 0.22 + self._hiss_lp(self.rng.standard_normal((n, 2))) * 0.004) * m.vinyl
        # room: early-reflection taps over the dry history
        H = len(self._room_hist)
        ext = np.concatenate([self._room_hist, x])
        wet = np.zeros_like(x)
        for d, g in self._room_taps:
            k = int(d * sr)
            wet += ext[H - k:H - k + n] * g
        self._room_hist = ext[-H:]
        y = x + self._room_lp(wet) * self._glide("room", m.room, n, span) + verb
        # tape wow and flutter: a slowly modulated fractional delay, continuous in absolute time; a changed depth
        # glides over the whole bar so the delay never jumps
        W = len(self._wow_hist)
        ext = np.concatenate([self._wow_hist, y])
        t = (self.samples_out + np.arange(n)) / sr
        w = self._glide("wow", m.wow, n, n)
        w = w[:, 0] if isinstance(w, np.ndarray) else w
        d = (0.0025 + 0.0016 * w * np.sin(2 * np.pi * 0.5 * t) + 0.0005 * w * np.sin(2 * np.pi * 3.3 * t + 1)) * sr
        pos = W + np.arange(n) - d
        grid = np.arange(len(ext))
        y = np.stack([np.interp(pos, grid, ext[:, c]) for c in (0, 1)], 1)
        self._wow_hist = ext[-W:]
        # tone: darker or more open tape; a new cutoff crossfades from the old filter, whose output stays continuous
        cut = int(m.tone)
        old = None
        if cut != self._tone_cut:
            new = StatefulFilter(_sos("lowpass", cut, 0, sr), 2)
            if self._tone_lp is not None:
                new.zi = self._tone_lp.zi.copy()
                old = self._tone_lp
            self._tone_lp, self._tone_cut = new, cut
        if old is None:
            y = self._tone_lp(y)
        else:
            k = min(n, span)
            fade = np.linspace(0, 1, k, endpoint=False)[:, None]
            faded = old(y[:k])
            y = self._tone_lp(y)
            y[:k] = faded + (y[:k] - faded) * fade
        if self.samples_out < 0.6 * sr:  # fade in at the very start of the stream
            y *= np.clip((self.samples_out + np.arange(n)) / (0.6 * sr), 0, 1)[:, None]
        self._comp.threshold, self._comp.ratio = m.threshold, m.ratio
        drive = self._glide("drive", m.drive, n, span)
        return soft_clip(self._comp(y), drive, 0.9)
