"""The written score: read from anything a model may answer, stored and read back the same, and written by the engine."""
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from gentle_stream import genres
from gentle_stream.song import COMPS, SECTIONS, SONG_BARS, Song
from gentle_stream.songwriter import write_song
from gentle_stream.style import MODES, Style

SCORE = {"form": ["intro A 2 .3 cl", "verse A 8 .6 cbdl", "hook B 8 .8 cbdl", "air B 4 .3 cl", "end A 4 .4 cbl"],
         "A": {"chords": "1-9:4 4-7:2 5-dom:2 6-7/3:8", "melody": "5:1 6:.5 r:.5 8:2 r:1 7:.5 6:.5 5:2", "register": "mid",
               "bass": "1:1.5 r:.5 5:1 a:1", "comp": "strum x.....x...x.....", "kick": "X.....x...x.....",
               "snare": "....x.......x..o", "hat": "x.x.x.x.x.x.x.x."},
         "B": {"chords": "4-add9:8 2-7:4 5-sus:4", "melody": "8:1.5 9:.5 10:1 r:1 9:1 7:1 5:2", "comp": "up",
               "groove": "bossa"}}
SONG = Song.from_dict(SCORE)
ANSWERS = json.loads((Path(__file__).parent / "data" / "song_answers.json").read_text())   # what real models answered


# ------------------------------------------------------------ reading
def test_a_score_is_read_as_written():
    assert [(s.name, s.part, s.bars, s.energy, s.layers) for s in SONG.form][:2] == [
        ("intro", "A", 2, 0.3, "cl"), ("verse", "A", 8, 0.6, "cbdl")]
    a, b = SONG.parts
    assert [(c.degree, c.colour, c.bass, c.beats) for c in a.chords] == [(1, "9", 1, 4), (4, "7", 1, 2), (5, "dom", 1, 2),
                                                                      (6, "7", 3, 8)]
    assert a.melody[:4] == ((5, 1.0), (6, 0.5), (None, 0.5), (8, 2.0)) and sum(x for _, x in a.melody) == 8
    assert (a.comp, a.hits, b.comp, b.hits) == ("strum", "x.....x...x.....", "up", "")
    assert dict(a.drums)["snare"] == "....x.......x..o" and b.groove == "bossa" and not b.drums
    assert SONG.bars == 26


@pytest.mark.parametrize("answer", ANSWERS, ids=lambda a: a["mood"][:12])
def test_what_real_models_answered_is_a_song_and_is_stored_the_same(answer):
    song = Song.from_dict(json.loads(answer["answer"])["song"])
    assert len(song.parts) >= 2 and all(p.chords and p.melody and p.bass and p.drums for p in song.parts)
    assert Song.from_dict(json.loads(json.dumps(song.to_dict()))) == song


@pytest.mark.parametrize("broken", [None, 3, "x", [], {}, {"form": []}, {"A": "1:4"}, {"A": {}}, {"A": {"chords": "h:4 9:2"}},
                                    {"A": {"melody": "la la la"}}, {"A": {"kick": "x..."}}])
def test_without_a_chord_line_or_a_melody_there_is_no_song(broken):
    assert Song.from_dict(broken) is None


def test_a_broken_field_is_left_out_and_the_rest_stays():
    song = Song.from_dict({"form": "nonsense", "A": {**SCORE["A"], "melody": "5:nan x", "bass": 7, "comp": "kazoo",
                                                     "kick": ["x"], "register": "whistle"},
                           "B": {"chords": ["4:4", None, "x:y", "5:4"], "groove": "polka", "melody": SCORE["B"]["melody"]}})
    a, b = song.parts
    assert a.chords == SONG.parts[0].chords and dict(a.drums).keys() == {"snare", "hat"}
    assert (a.melody, a.bass, a.comp, a.register) == ((), (), "", "mid")
    assert b.degrees == (4, 5) and b.groove == "" and b.melody == SONG.parts[1].melody
    assert song.bars >= SONG_BARS[0] and {s.part for s in song.form} == {"A", "B"}      # a form of its own


def test_every_size_is_bounded():
    song = Song.from_dict({"form": [f"s{i} A 99 7 cbdl" for i in range(40)],
                           "A": {"chords": "1:4 " * 200, "melody": "5:.25 99:.25 -99:.25 " * 400, "bass": "1:.25 " * 500,
                                 "kick": "x" * 9000}})
    part = song.parts[0]
    assert len(song.form) <= SECTIONS and song.bars <= SONG_BARS[1] and all(0 <= s.energy <= 1 for s in song.form)
    assert sum(c.beats for c in part.chords) <= 32 and sum(b for _, b in part.melody) <= 32
    assert sum(b for _, b in part.bass) <= 8 and len(dict(part.drums)["kick"]) == 32
    assert all(-7 <= s <= 15 for s, _ in part.melody if s is not None)


def test_a_section_without_the_melody_is_short():
    song = Song.from_dict({**SCORE, "form": ["intro A 16 .3 cb", "verse A 16 .6 cbdl"]})
    assert [s.bars for s in song.form] == [8, 16]


def test_no_garbage_ever_raises_and_what_is_read_is_stored_the_same():
    rng = np.random.default_rng(1)
    pieces = ["1", "5", "-3", "r", ":", ":.5", ":1/3", "4", "/3", "-dom", " ", " ", " ", "x", "X", ".", "o", "a", "A", "cbdl",
              "0.4", "strum"]

    def text():
        return "".join(rng.choice(pieces) for _ in range(rng.integers(60)))

    read = 0
    for _ in range(300):
        song = Song.from_dict({"form": [text() for _ in range(rng.integers(9))],
                               **{n: {k: text() for k in ("chords", "melody", "bass", "comp", "kick", "hat", "groove")}
                                  for n in "AB"}})
        read += song is not None
        assert song is None or Song.from_dict(json.loads(json.dumps(song.to_dict()))) == song
    assert read > 100


# ------------------------------------------------------------ in a style
def test_a_style_keeps_its_song_and_shows_its_chords():
    style = Style.from_dict({"song": SCORE, "progression": [2, 2, 2]})
    assert style.song == SONG and style.progression == (1, 4, 5, 6)
    assert Style.from_dict(json.loads(json.dumps(style.to_dict()))) == style
    assert Style.from_dict({"bpm": 60}, style).song == SONG == Style.from_dict({"song": "broken"}, style).song
    assert Style.from_dict({"song": None}, style).song is None is Style().song
    old = Style().to_dict()
    old.pop("song")
    assert Style.from_dict(old) == Style()                     # saved before songs existed


# ------------------------------------------------------------ written by the engine
def test_the_next_song_keeps_the_mood_and_nothing_of_the_score():
    style = Style(name="Rain", mood="rain", key="A", bpm=70, energy=0.3, groove="bossa", song=SONG, chords="nylon")
    seen = set()
    for seed in range(20):
        other = style.variation(np.random.default_rng(seed))
        assert other == style.variation(np.random.default_rng(seed))
        assert (other.name, other.mood, other.genre, other.mode, other.energy, other.chords) == \
               ("Rain", "rain", "lofi", "minor", 0.3, "nylon")
        tonality = other.summary().split(" · ")[1]
        assert tonality != "A minor" and 0 < abs(other.bpm - 70) <= 8 and other.groove == ""   # its rhythm is the song's
        assert not {p.degrees[:4] for p in other.song.parts} & {p.degrees[:4] for p in SONG.parts}
        assert not {p.melody for p in other.song.parts} & {p.melody for p in SONG.parts}
        seen.add(other.song)
    assert len(seen) == 20
    follow = other.variation(np.random.default_rng(1)).variation(np.random.default_rng(2))   # and on and on
    assert follow.song not in (other.song, SONG)


@pytest.mark.parametrize("mode", list(MODES))
def test_the_engine_writes_whole_songs(mode):
    for seed in range(8):
        song = write_song(Style(mode=mode, genre=genres.NAMES[seed % len(genres.NAMES)]), np.random.default_rng(seed))
        assert len(song.parts) >= 2 and song.bars >= 32
        assert all(p.chords and p.melody and p.bass and p.comp in COMPS for p in song.parts)
        assert Song.from_dict(song.to_dict()) == song


def test_a_song_without_drums_is_followed_by_one_without_drums():
    quiet = replace(SONG, form=tuple(replace(s, layers=s.layers.replace("d", "")) for s in SONG.form))
    for seed in range(5):
        song = write_song(Style(song=quiet), np.random.default_rng(seed))
        assert not any("d" in s.layers for s in song.form)


def test_a_style_is_described_in_a_line_for_the_next_request():
    line = Style.from_dict({"key": "F#", "song": SCORE}).brief()
    assert "\n" not in line and "F# minor" in line and "A2 A8 B8 B4 A4" in line and "1-4-5-6" in line and "5 6 8 7 6 5" in line
    assert "D minor" in Style().brief() and "A8" in Style().brief()
