import time

import numpy as np
import pytest

from gentle_stream.engine import SR, Engine
from gentle_stream.style import Style


@pytest.fixture(autouse=True)
def procedural_backend(tmp_path, monkeypatch):
    """These tests pin the procedural instruments: no soundfont in an empty cache (samples: test_samples.py)."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))


def render(engine, bars):
    return [engine.render_bar() for _ in range(bars)]


def test_bar_shape_and_length_follow_the_tempo():
    e = Engine(Style(bpm=80), seed=1)
    assert e.backend == "procedural"
    bar = e.render_bar()
    assert bar.dtype == np.float32 and bar.shape == (int(round(3.0 * SR)), 2)


def test_output_is_audible_and_never_clips():
    x = np.concatenate(render(Engine(Style(drums="busy", energy=1.0, brightness=1.0), seed=2), 10))
    assert np.max(np.abs(x)) < 1.0
    rms_db = 20 * np.log10(np.sqrt(np.mean(x[SR:] ** 2)))
    assert -30 < rms_db < -6


def test_same_seed_is_deterministic():
    a = np.concatenate(render(Engine(seed=7), 3))
    b = np.concatenate(render(Engine(seed=7), 3))
    assert np.array_equal(a, b)


def test_bars_join_without_clicks():
    """The step across each bar boundary is no larger than the steps inside the music itself."""
    bars = render(Engine(Style(drums="soft"), seed=3), 8)
    inner = np.concatenate([np.abs(np.diff(b, axis=0)) for b in bars])
    limit = np.max(inner)
    for a, b in zip(bars, bars[1:]):
        assert np.all(np.abs(b[0] - a[-1]) <= limit)


def test_renders_much_faster_than_real_time():
    e = Engine(Style(chords="pad", lead="nylon", drums="busy"), seed=4)
    t0 = time.perf_counter()
    bars = render(e, 6)
    elapsed = time.perf_counter() - t0
    assert elapsed < sum(len(b) for b in bars) / SR / 4


def test_queued_style_starts_a_new_piece_at_the_next_bar():
    e = Engine(Style(name="A", bpm=72), seed=5)
    e.render_bar()
    e.queue_style(Style(name="B", bpm=120))
    assert e.style.name == "A"            # nothing changes mid-bar
    bar = e.render_bar()
    assert e.style.name == "B" and e.piece == 2 and len(bar) == int(round(2.0 * SR))


def test_next_keeps_the_mood_and_changes_the_piece():
    base = Style(name="Rain", mood="rainy night", mode="dorian", energy=0.3, brightness=0.2)
    e = Engine(base, seed=6)
    e.render_bar()
    first_seed = e.seed
    e.queue_next()
    e.render_bar()
    assert e.piece == 2 and e.seed != first_seed
    assert (e.style.mood, e.style.mode, e.style.energy, e.style.brightness) == ("rainy night", "dorian", 0.3, 0.2)


def test_a_queued_style_wins_over_a_queued_next():
    e = Engine(seed=8)
    e.queue_style(Style(name="Chosen"))
    e.queue_next()
    e.render_bar()
    assert e.style.name == "Chosen" and e.piece == 2


@pytest.mark.parametrize("mode", ["minor", "major", "dorian", "phrygian", "lydian", "mixolydian"])
def test_every_mode_and_instrument_renders(mode):
    for chords, lead in (("piano", "rhodes"), ("nylon", "pad"), ("pad", "none")):
        x = np.concatenate(render(Engine(Style(mode=mode, chords=chords, lead=lead), seed=9), 3))
        assert np.all(np.isfinite(x)) and np.max(np.abs(x)) > 0.01


def test_engine_follows_the_song_form():
    e = Engine(Style(bpm=120), seed=10)
    seen = []
    for _ in range(20):
        e.render_bar()
        if not seen or seen[-1] != e.section:
            seen.append(e.section)
    assert seen == ["intro", "A", "B"]
    e.queue_next()
    e.render_bar()
    assert e.section == "intro" and e.bar == 1


def test_reverb_tail_rings_on_after_the_music_stops():
    """The convolution reverb keeps its tail across bars: silence the scheduler and the next bar still rings."""
    e = Engine(Style(space=1.0, vinyl=0.0, drums="busy", energy=1.0), seed=11)
    render(e, 4)
    e._schedule_bar = lambda: None
    e._acc[:] = 0                                  # no note tails left: only the master chain's state remains
    quiet = e.render_bar()
    rms = lambda a: float(np.sqrt(np.mean(a ** 2)))
    late = quiet[int(0.5 * SR):int(0.8 * SR)]      # after the 0.35 s early-reflection room has died out
    assert rms(late) > 1e-3 and rms(quiet[-SR // 4:]) < rms(late)


# ------------------------------------------------------------ playing a given piece again
def plans(engine, bars):
    """What the composer plays in the next `bars` bars, without rendering them."""
    return [engine.composer.plan(b) for b in range(bars)]


def test_a_queued_seed_plays_the_same_piece_again():
    first = Engine(Style(name="Rain", lead_density=0.9), seed=21)
    first.render_bar()
    again = Engine(Style(genre="jazz"), seed=22)
    again.render_bar()
    again.queue_style(first.style, first.seed)
    again.render_bar()
    assert (again.seed, again.style, again.bar) == (first.seed, first.style, 1)
    assert plans(again, 44) == plans(first, 44)


def test_the_pieces_after_a_given_seed_go_on_as_before():
    e = Engine(Style(mood="rain"), seed=23)
    e.queue_style(Style(mood="rain"), 99)
    e.render_bar()
    e.queue_next()
    e.render_bar()
    assert e.seed != 99 and e.style.mood == "rain" and e.piece == 3
    e.queue_style(Style(mood="sun"))               # without a seed a style is a new piece, as always
    e.render_bar()
    assert e.seed != 99


def test_a_playlist_plays_each_whole_piece_in_order_and_around_again(monkeypatch):
    from gentle_stream import engine as module

    monkeypatch.setattr(module, "PIECE_BARS", 3)   # the rule, without rendering 44 bars per piece
    e = Engine(seed=24)
    e.render_bar()
    e.queue_playlist("Night", [(Style(name="One", bpm=140), 1), (Style(name="Two", bpm=140), 2)])
    seen = []
    for _ in range(8):
        e.render_bar()
        seen.append((e.playlist, e.style.name, e.seed, e.bar))
    assert seen == [("Night", "One", 1, 1), ("Night", "One", 1, 2), ("Night", "One", 1, 3),
                    ("Night", "Two", 2, 1), ("Night", "Two", 2, 2), ("Night", "Two", 2, 3),
                    ("Night", "One", 1, 1), ("Night", "One", 1, 2)]


def test_next_moves_along_a_playlist_and_a_style_leaves_it():
    e = Engine(seed=25)
    e.queue_playlist("Night", [(Style(name="One"), 1), (Style(name="Two"), 2)])
    e.queue_next()                                 # a queued playlist wins, like a queued style
    e.render_bar()
    assert (e.style.name, e.playlist) == ("One", "Night")
    e.queue_next()
    e.render_bar()
    assert (e.style.name, e.seed) == ("Two", 2)
    e.queue_style(Style(name="Mood"))
    e.render_bar()
    assert (e.style.name, e.playlist) == ("Mood", None)


def test_a_whole_piece_is_the_song_form_once():
    from gentle_stream.composer import FIRST_FORM, PIECE_BARS

    e = Engine(seed=26)
    sections = [p.section for p in plans(e, PIECE_BARS + 1)]
    assert PIECE_BARS == sum(n for _, n in FIRST_FORM) == 44
    assert (sections[0], sections[-2], sections[-1]) == ("intro", "release", "A")


# ------------------------------------------------------------ grooves
def test_a_queued_groove_changes_only_the_rhythm_from_the_next_bar():
    from dataclasses import replace

    e = Engine(Style(name="Rain", energy=0.8), seed=27)
    for _ in range(5):
        e.render_bar()
    before, seed, plan = e.style, e.seed, e.composer.plan(6)
    e.queue_groove("half-time")
    assert e.style.groove == ""                    # nothing changes mid-bar
    e.render_bar()
    assert e.style == replace(before, groove="half-time")
    assert (e.piece, e.seed, e.bar, e.composer.plan(6)) == (1, seed, 6, plan)
    e.queue_next()
    e.render_bar()
    assert e.piece == 2 and e.style.groove == "half-time"


def test_a_groove_waits_for_a_queued_piece_and_a_later_style_replaces_it():
    e = Engine(seed=28)
    e.queue_style(Style(name="Chosen"))
    e.queue_groove("bossa")
    e.render_bar()
    assert (e.style.name, e.style.groove) == ("Chosen", "bossa")
    e.queue_groove("half-time")
    e.queue_style(Style(name="Later"))
    e.render_bar()
    assert (e.style.name, e.style.groove) == ("Later", "")
    e.queue_style(Style(genre="jazz"))
    e.queue_groove("bossa")                        # jazz has no grooves yet: it plays as always
    e.render_bar()
    assert (e.style.genre, e.style.groove) == ("jazz", "")
