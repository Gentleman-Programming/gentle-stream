"""How a written score is played: as written where it is musical, and musical where it is not."""
import json
from dataclasses import replace

import numpy as np
import pytest

from gentle_stream.arranger import BASS_RANGE, LEAD_RANGE, SongComposer, phrase, swung
from gentle_stream.composer import Composer
from gentle_stream.song import Song
from gentle_stream.songwriter import write_song
from gentle_stream.style import MODES, Style
from tests.test_song import ANSWERS, SCORE, SONG

TON = 48
WILD = Song.from_dict({"form": ["a A 7 1 cbdl", "b B 9 .9 cbdl", "c A 5 .2 l"],      # what no musician would write
                       "A": {"chords": "7-9:2 2-sus:6 4-add9/7:2 5-dom:6", "melody": "1:.25 15:.25 -7:.25 2:.25 " * 30,
                             "bass": "7:.25 " * 30, "comp": "stabs xxxxxxxxxxxxxxxx", "kick": "X" * 16},
                       "B": {"chords": "3-dom:4 7:4 1-9:2 1-7:2", "melody": "4:4 4:4 4:4 7:4", "bass": "a:4", "comp": "down"}})
STYLES = ([Style(song=SONG), *(Style(song=WILD, mode=m) for m in ("minor", "lydian", "major"))]
          + [Style.from_dict(json.loads(a["answer"])) for a in ANSWERS]
          + [Style(mode=m, song=write_song(Style(mode=m), np.random.default_rng(i))) for i, m in enumerate(MODES)])


def plans(style, seed=1, bars=None, rate=8):
    c = SongComposer(style, seed, TON, None, rate)
    return [c.plan(b) for b in range(bars or style.song.bars)]


def chord_at(p, beat):
    return p.passing if p.passing is not None and beat >= 2 else p.chord


def bears(chord):
    """Intervals over the root that may rest on `chord`: its tones and a 9th, 6th, 11th or 7th of the key."""
    iv = {(t - chord.tones[0]) % 12 for t in chord.tones}
    return iv | ({2, 9, 11} if 4 in iv and 10 not in iv else {2} if 4 in iv else {2, 5, 10})


# ------------------------------------------------------------ form and harmony
def test_the_form_is_played_as_written():
    ps = plans(Style(song=SONG))
    assert [p.bar for p in ps if p.section_bar == 0] == [0, 2, 10, 18, 22]
    assert [sorted(ps[b].layers) for b in (0, 2, 18, 22)] == [
        ["chords", "lead"], ["bass", "chords", "drums", "lead"], ["chords", "lead"], ["bass", "chords", "lead"]]
    assert [p.section for p in ps if p.section_bar == 0] == ["intro", "A", "B", "breakdown", "release"]  # as genres know them
    assert ps[0].energy < ps[2].energy < ps[10].energy
    assert [ps[b].bars for b in (0, 2, 10)] == [2, 8, 8] and ps[1].following == "A"


def test_the_style_still_takes_layers_away_and_scales_the_energy():
    assert not any("drums" in p.layers for p in plans(Style(song=SONG, drums="none")))
    assert not any("lead" in p.layers for p in plans(Style(song=SONG, lead="none")))
    assert plans(Style(song=SONG, energy=0.1))[2].energy < plans(Style(song=SONG, energy=0.9))[2].energy


def test_chords_last_half_a_bar_or_two_with_their_colour():
    verse = plans(Style(song=SONG, mode="minor"))[2:6]
    assert verse[0].chord.tones == (0, 3, 7, 10, 14) and verse[0].passing is None          # im9, a whole bar
    assert verse[1].chord.degree == 4 and verse[1].passing.tones == (7, 11, 14, 17)        # iv7 V7: half each
    assert verse[2].chord == verse[3].chord and verse[2].chord.degree == 6                 # two bars
    assert verse[2].song.bass[0][0].midi % 12 == (TON + verse[2].chord.tones[1]) % 12      # /3: its third in the bass


def test_ninths_and_fourths_that_grate_are_left_out():
    song = Song.from_dict({"A": {"chords": "3-9:4 7-9:4 4-sus:4 1-add9:4"}})               # E, B and F in C major
    chords = [p.chord.tones for p in plans(Style(song=song, mode="major"))[:4]]
    assert chords[0] == (4, 7, 11, 14) and chords[1] == (11, 14, 17, 21)                   # no flat ninth
    assert chords[2] == (5, 9, 12, 17) and chords[3] == (0, 4, 7, 14)                      # no raised fourth


@pytest.mark.parametrize("style", STYLES)
def test_the_song_closes_on_its_tonic(style):
    last = plans(style)[-1]
    assert chord_at(last, 2).degree == 1


# ------------------------------------------------------------ melody
def test_a_melody_in_the_key_is_heard_as_written():
    song = Song.from_dict({"form": ["a A 4 .5 cl", "b A 4 .5 cl"],
                           "A": {"chords": "1:16", "melody": "5:1 6:.5 5:.5 3:2 r:1 1:.5 2:.5 3:2 8:1.5 7:.5 5:2 3:2 r:2"}})
    line = [(4 * p.bar + n.beat, n.midi - TON - 24, n.length) for p in plans(Style(song=song, mode="major"))[:4]
            for n in p.melody]
    assert line == [(0, 7, 1), (1, 9, .5), (1.5, 7, .5), (2, 4, 2), (5, 0, .5), (5.5, 2, .5), (6, 4, 2), (8, 12, 1.5),
                    (9.5, 11, .5), (10, 7, 2), (12, 0, 2)]                                  # and it ends on the tonic


@pytest.mark.parametrize("style", STYLES)
def test_whatever_the_score_says_the_melody_fits_the_chords(style):
    strong = leaning = 0
    for p in plans(style, bars=2 * style.song.bars):
        for n in p.melody:
            assert LEAD_RANGE[0] - 3 <= n.midi <= LEAD_RANGE[1] + 3 and n.length > 0       # a snap may step outside
            if n.beat not in (0, 2):
                continue
            strong += 1
            chord = chord_at(p, n.beat)
            if (n.midi - TON - chord.tones[0]) % 12 not in bears(chord):
                assert n.length < 1                                                         # only a passing lean
                leaning += 1
    assert strong and leaning <= 0.15 * strong


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("rate", [3, 6])
def test_crowded_phrases_are_thinned_and_breathe(style, rate):
    for part in style.song.parts:
        if not part.melody:
            continue
        notes, bars = phrase(part, rate)
        assert all(sum(b <= at / 4 < b + 1 for at, *_ in notes) <= rate for b in range(bars))
        assert 4 * bars - sum(length for *_, length in notes) >= min(2, bars / 2) - 0.01
        assert all(a[0] + a[2] <= b[0] + 0.01 for a, b in zip(notes, notes[1:]))            # one voice


def test_a_phrase_comes_back_and_moves_on_inside_a_long_section():
    song = Song.from_dict({"form": ["a A 16 .5 cl", "b A 4 .5 cl"],
                           "A": {"chords": "1-7:8", "melody": "1:1 3:.5 5:1.5 r:1 6:1 5:2 r:1"}})
    ps = plans(Style(song=song))
    said = [tuple((p.bar % 2, n.beat, n.midi) for p in ps[b:b + 2] for n in p.melody) for b in range(0, 16, 2)]
    assert said[0] == said[1] and said[4] == ()                    # repeated, and a silence to breathe
    assert len(set(said)) >= 4


def test_a_part_without_a_melody_gets_the_shared_composers():
    song = Song.from_dict({"form": ["a A 8 .5 cbdl", "b B 8 .7 cbdl"], "A": {"chords": "1:4 4:4"}, "B": SCORE["B"]})
    style = Style(song=song, lead_density=0.9)
    ps = plans(style)
    motif = Composer(style, 1, TON).motif
    assert ps[0].melody and [n.beat for n in ps[0].melody] == [b for b, _, _ in motif if b < 4]
    assert [n.beat for n in ps[8].melody] == [0, 1.5, 2]           # and the other part keeps its own


# ------------------------------------------------------------ rhythm
def test_the_rhythm_of_the_song_is_played_on_its_chords():
    p = plans(Style(song=SONG))[3]                                 # iv7 | V7
    assert [(h.beat, h.voice) for h in p.song.comp] == [(0, None), (1.5, None), (2.5, None)]
    assert p.song.comp[1].length == 0.5                            # stops where the chord changes
    bass = [(n.beat, n.midi % 12) for n, _ in p.song.bass]
    assert bass[0] == (0, 5) and (2, 7) in bass
    assert {v for v, _, _ in p.song.drums} == {"kick", "snare", "hat"}
    quiet = plans(Style(song=SONG))[18]
    assert quiet.song.groove == "bossa" and not quiet.song.drums and not quiet.song.bass   # left out: the genre's own
    assert [h.voice for h in quiet.song.comp][:3] == [0, 1, 2]


@pytest.mark.parametrize("style", STYLES)
def test_the_bass_is_one_voice_in_its_range_with_the_chord_under_every_change(style):
    for p in plans(style):
        notes = [n for n, _ in p.song.bass]
        assert all(BASS_RANGE[0] - 2 <= n.midi <= BASS_RANGE[1] + 2 for n in notes)
        assert all(a.beat + a.length <= b.beat + 1e-6 for a, b in zip(notes, notes[1:]))
        if notes and p.passing is not None:
            first = next(n for n in notes if n.beat >= 2)
            assert first.beat <= 2.5 and (first.midi - TON) % 12 in {t % 12 for t in p.passing.tones}


def test_the_chords_leave_room_for_the_melody():
    song = Song.from_dict({"form": ["a A 8 .5 cbl", "b A 8 .5 cbl"], "A": {"chords": "1-7:16", "melody": "8:3 r:1 8:3 8:1"}})
    p = plans(Style(song=song, mode="major"))[0]
    assert p.song.clear([64, 67, 71], 0) == [64, 67]               # no major seventh a semitone under the held tonic


def test_swing_moves_the_off_beats_and_leaves_triplets():
    assert [round(swung(b, 0.3), 3) for b in (0, .5, 1, 1.5)] == [0, .665, 1, 1.665]
    assert swung(0.5, 0) == 0.5 and swung(1 / 3, 0.3) == 1 / 3
    beats = [swung(i / 4, 0.3) for i in range(16)]
    assert beats == sorted(beats)


# ------------------------------------------------------------ an endless stream
def test_the_first_time_through_is_the_score_and_later_ones_vary_it():
    style, n = Style(song=SONG), SONG.bars

    def notes(ps):
        return [(p.melody, p.layers, p.song, p.chord) for p in ps]

    assert notes(plans(style, 1)) == notes(plans(style, 2))        # the score, whatever the seed
    assert plans(style, 1, 4 * n) == plans(style, 1, 4 * n)
    a, b = plans(style, 1, 4 * n)[n:], plans(style, 2, 4 * n)[n:]
    assert notes(a) != notes(b)
    assert a[0].section == "A" and [p.chord for p in a[:8]] == [p.chord for p in plans(style)[2:10]]   # no second intro


def test_a_song_plays_the_same_notes_at_another_tempo_or_without_drums():
    def notes(style):
        return [(p.melody, p.chord, p.passing, p.song.bass, p.song.comp) for p in plans(style, 3, 3 * SONG.bars)]

    style = Style(song=SONG)
    assert notes(style) == notes(replace(style, bpm=60)) == notes(replace(style, drums="none"))
