"""Lo-fi: what `schedule` plays, measured through a spy voice set (no audio is rendered)."""
import hashlib
import itertools
from dataclasses import replace

import numpy as np
import pytest

from gentle_stream.composer import Composer
from gentle_stream.engine import SR, Engine
from gentle_stream.genres import lofi
from gentle_stream.genres.base import Piece
from gentle_stream.style import KEYS, Style

G = lofi.GENRE


class Spy:
    """Stands in for the genre's voices: every call returns a distinct marker array that `add` maps back."""

    def __init__(self):
        self.made, self._keep = {}, []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def make(*args, **kwargs):
            x = np.zeros(4)
            self._keep.append(x)
            self.made[id(x)] = (name, args)
            return x
        return make


def run(style, seed=7, bars=44):
    """Every sound of the first `bars` bars: (bar, voice, beat, gain, arguments), and the bar plans."""
    ton = 48 + KEYS.index(style.key)
    ton = ton - 12 if ton > 54 else ton
    composer, spy = Composer(style, seed, ton, G.chord), Spy()
    piece = Piece(style, np.random.default_rng(seed), spy, ton, SR, np.zeros((16, 2)))
    events, now = [], {}

    def add(sig, t, pan=0.0, g=1.0):
        name, args = spy.made[id(sig)]
        events.append((now["bar"], name, round(float(t) * style.bpm / 60, 6), round(float(g), 6),
                       tuple(round(float(a), 6) for a in args)))
    piece.add = add
    G.start(piece)
    plans = [composer.plan(b) for b in range(bars)]
    for bar, plan in enumerate(plans):
        now["bar"] = bar
        G.schedule(piece, plan)
    return events, plans


def digest(style, seed):
    return hashlib.sha256(repr(run(style, seed)[0]).encode()).hexdigest()[:16]


# recorded from v0.2.0, before grooves existed
V020 = [
    (Style(), 7, "98ea852f9dd046d8"),
    (Style(drums="busy", energy=0.9, chords="rhodes", lead="nylon", swing=0.2), 11, "7005c15abcc0dae0"),
    (Style(drums="soft", energy=0.3, mode="major", key="G", bpm=84), 3, "4bced24c1f30bce1"),
    (Style(drums="none", lead="none"), 5, "15a73ef68771bba0"),
]


@pytest.mark.parametrize("style, seed, expected", V020)
def test_a_style_without_a_groove_plays_exactly_what_v020_played(style, seed, expected):
    assert digest(style, seed) == expected


# ------------------------------------------------------------ grooves
GROOVES = tuple(G.grooves)
FULL = Style(energy=0.7, lead_density=0.9)
DRUM_VOICES = ("kick", "brush", "rim", "hat", "maraca", "conga")


def drums(events, bar, voice):
    return [round(e[2], 2) for e in events if e[0] == bar and e[1] == voice]


def shape(style, bars=(4, 5)):
    """What a listener notices in two bars, on a 16th-note grid: kicks, snares, hats and percussion, bass, chords."""
    events, _ = run(replace(style, lead="none"))
    def on(*voices):
        return frozenset((b, round(e[2] * 12) / 12) for b in bars for e in events if e[0] == b and e[1] in voices)
    return on("kick"), on("brush", "rim"), on("hat", "maraca", "conga"), on("sub"), on("piano")


def test_lofi_has_six_to_eight_described_grooves():
    assert 6 <= len(GROOVES) <= 8
    for name, groove in G.grooves.items():
        assert name == name.strip().lower() and " " not in name
        assert groove.description and "\n" not in groove.description


@pytest.mark.parametrize("a, b", list(itertools.combinations(GROOVES, 2)))
def test_any_two_grooves_differ_in_most_of_what_a_listener_notices(a, b):
    pairs = list(zip(shape(replace(FULL, groove=a)), shape(replace(FULL, groove=b))))
    different = [len(x ^ y) >= 0.4 * max(1, len(x | y)) for x, y in pairs]   # more than a stray note
    assert sum(different) >= 3, (a, b, different)


@pytest.mark.parametrize("groove", GROOVES)
def test_a_groove_changes_the_rhythm_and_keeps_the_harmony_and_the_melody(groove):
    (old, plans), (new, same) = run(FULL), run(replace(FULL, groove=groove))
    assert plans == same                                       # the composer's piece is untouched
    for bar, p in enumerate(plans):
        lead = [e[4][0] for e in new if e[0] == bar and e[1] == "piano" and e[4][2] == 0.9]
        assert lead == ([n.midi for n in p.melody] if "lead" in p.layers else [])
        tones = {(t + p.key_offset + 50) % 12 for c in (p.chord, p.passing) if c for t in c.tones}
        chords = {int(e[4][0]) % 12 for e in new if e[0] == bar and e[1] == "piano" and e[4][2] != 0.9
                  and not (e[4][2] == 0.6 and e[3] == 0.08)}
        assert chords and chords <= tones
        bass = [int(e[4][0]) % 12 for e in new if e[0] == bar and e[1] == "sub"]
        assert bass[0] == p.bass[0].midi % 12                  # every bar starts from the chord's root
        assert set(bass) <= tones | {n.midi % 12 for n in p.bass}


@pytest.mark.parametrize("groove", GROOVES)
def test_a_passing_chord_is_always_heard_and_never_clashes(groove):
    events, plans = run(replace(FULL, lead="none", groove=groove), bars=88)
    passing = [p for p in plans if p.passing is not None]
    assert passing
    for p in passing:
        first = [e for e in events if e[0] == p.bar and e[1] == "piano" and e[2] < 1.7]
        second = [e for e in events if e[0] == p.bar and e[1] == "piano" and e[2] >= 1.7]
        ring = 60 / FULL.bpm
        assert second and all(e[2] + e[4][1] / ring <= 2.1 for e in first)


@pytest.mark.parametrize("groove", GROOVES)
def test_ghost_notes_belong_to_the_full_sections(groove):
    full, _ = run(replace(FULL, groove=groove))
    quiet, plans = run(replace(FULL, energy=0.1, groove=groove))   # every section below the middle
    bar = next(p.bar for p in plans if "drums" in p.layers)
    count = lambda events: sum(e[1] in DRUM_VOICES for e in events if e[0] in (bar, bar + 1))
    assert 0 < count(quiet) < count(full)                      # thinner, but still that groove


@pytest.mark.parametrize("groove", GROOVES)
def test_no_drums_means_no_drums_in_any_groove(groove):
    events, _ = run(replace(FULL, drums="none", groove=groove))
    assert not [e for e in events if e[1] in DRUM_VOICES] and [e for e in events if e[1] == "sub"]


def test_the_named_feels_are_what_they_say():
    events = {g: run(replace(FULL, lead="none", groove=g))[0] for g in GROOVES}
    near = lambda xs: [round(x * 4) / 4 for x in xs]
    assert {round(x) for x in drums(events["four-floor"], 4, "kick")} == {0, 1, 2, 3}
    assert near(e[2] for e in events["half-time"] if e[0] == 4 and e[1] == "brush" and e[3] > 0.1) == [2]
    assert near(e[2] for e in events["boom-bap"] if e[0] == 4 and e[1] == "brush" and e[3] > 0.1) == [1, 3]
    assert not [e for e in events["drumless"] if e[1] in ("kick", "brush", "hat")]
    assert [e for e in events["drumless"] if e[1] in ("maraca", "conga")]
    late = [e[2] for e in events["laid-back"] if e[1] == "brush" and e[3] > 0.1]
    assert late and all(0.03 < x % 1 < 0.12 for x in late)      # the backbeat drags behind the beat
    thirds = {round(x * 3) for x in drums(events["six-eight"], 4, "hat")}
    assert thirds == set(range(12))                             # triplets: two bars of 6/8


def test_the_swing_of_the_style_still_moves_a_swung_groove():
    def late(swing):
        return [e[2] for e in run(replace(FULL, lead="none", groove="boom-bap", swing=swing))[0]
                if e[0] == 5 and e[1] == "hat" and 0.7 < e[2] % 1 < 0.95]   # the 16th before the next bar
    straight, swung = late(0.0), late(0.3)
    assert straight and all(b - a > 0.02 for a, b in zip(straight, swung))


@pytest.mark.parametrize("groove", GROOVES)
@pytest.mark.parametrize("chords, amount", [("piano", "busy"), ("pad", "soft")])
def test_every_groove_renders_cleanly_and_the_same_per_seed(groove, chords, amount):
    style = Style(groove=groove, chords=chords, drums=amount, energy=0.9, bpm=92)
    def render():
        e = Engine(style, seed=31, samples=False)
        return [e.render_bar() for _ in range(8)]
    bars = render()
    x = np.concatenate(bars)
    assert np.all(np.isfinite(x)) and 0.05 < np.max(np.abs(x)) < 1.0
    limit = np.max(np.concatenate([np.abs(np.diff(b, axis=0)) for b in bars]))
    assert all(np.all(np.abs(b[0] - a[-1]) <= limit) for a, b in zip(bars, bars[1:]))
    assert np.array_equal(x, np.concatenate(render()))


@pytest.mark.parametrize("groove", GROOVES)
def test_a_final_chord_is_held_not_grooved(groove):
    from gentle_stream import moments

    style = Style(groove=groove, bpm=80)
    p = moments.plan("epic", 12, style)
    events = {}
    for g in ("", groove):
        composer = Composer(style, 3, 50, G.chord, p.sections)
        spy, out = Spy(), []
        piece = Piece(replace(style, groove=g), np.random.default_rng(3), spy, 50, SR, np.zeros((16, 2)))
        piece.add = lambda sig, t, pan=0.0, gain=1.0: out.append((spy.made[id(sig)], round(t, 6), gain))
        G.start(piece)
        G.stinger(piece, composer.plan(p.end_bar))
        events[g] = out
    assert events[groove] == events[""]
