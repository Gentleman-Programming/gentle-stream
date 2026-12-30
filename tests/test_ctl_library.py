"""`gentle-stream ctl` commands for saved pieces, playlists and WAV export."""
import json
import os

import numpy as np
import pytest
from scipy.io import wavfile

from gentle_stream import export, main
from gentle_stream.engine import SR, Engine
from gentle_stream.library import Library
from gentle_stream.style import Style
from tests.test_daemon import runtime, wait_for  # noqa: F401  (fixture: private runtime dir, fake audio, cleanup)
from tests.test_main import ENVELOPE_KEYS, FakeClient, fake_state

RAIN = Style(name="Rain", mood="rainy night", key="F", bpm=140)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """The user's library in a private config dir, with no player and none allowed to start."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setattr("gentle_stream.client.ensure", lambda *a: pytest.fail("must not start a player"))
    monkeypatch.chdir(tmp_path)
    return Library()


@pytest.fixture
def audible(lib, monkeypatch):
    """A player whose audible piece is RAIN with seed 42 while another style is already being rendered."""
    state = fake_state(RAIN)
    state["now"].update(seed=42, engine="0.2.0", playlist=None)
    state["style"] = Style(name="Ahead").to_dict()
    client = FakeClient(state)
    monkeypatch.setattr("gentle_stream.client.connect", lambda: client)
    return client


@pytest.fixture
def short(monkeypatch):
    """Two-bar pieces, so an export renders quickly."""
    monkeypatch.setattr("gentle_stream.engine.PIECE_BARS", 2)


def ctl(capsys, *argv):
    code = main(["ctl", *argv, "--json"])
    out, err = capsys.readouterr()
    assert err == "" and out.count("\n") == 1
    return code, json.loads(out)


def failure(code, message):
    return 1, {"ok": False, "error": {"code": code, "message": message}}


def shelf(lib):
    """What every library command answers after its change."""
    return {"pieces": [p.to_dict() for p in lib.pieces()], "playlists": [p.to_dict() for p in lib.playlists()]}


# ------------------------------------------------------------ save
def test_save_keeps_the_audible_piece_not_the_one_rendered_ahead(audible, lib, capsys):
    code, data = ctl(capsys, "save")
    (piece,) = lib.pieces()
    assert (piece.name, piece.style, piece.seed, piece.engine) == ("Rain", RAIN, 42, "0.2.0")
    assert code == 0 and data == {"ok": True, "piece": piece.to_dict(), **shelf(lib)}
    assert audible.detached and [r[0] for r in audible.requests] == ["state"]


def test_save_takes_a_name_and_a_playlist(audible, lib, capsys):
    code, data = ctl(capsys, "save", "Late", "café", "--playlist", "Night work")
    assert code == 0 and data["piece"]["name"] == "Late café"
    assert data["playlists"] == [{"name": "Night work", "pieces": [data["piece"]["id"]]}]
    assert main(["ctl", "save", "Again"]) == 0
    assert capsys.readouterr().out == f"saved “Again” ({lib.pieces()[1].id})\n"


def test_save_needs_a_player_that_answers_the_seed(lib, monkeypatch, capsys):
    assert ctl(capsys, "save") == failure("nothing_playing", "nothing is playing")
    monkeypatch.setattr("gentle_stream.client.connect", lambda: FakeClient(fake_state(RAIN)))   # a v0.2.0 player
    assert ctl(capsys, "save") == failure("unavailable", "the player is an older version: stop it and start it again")
    assert not lib.path.exists()


# ------------------------------------------------------------ without a player
def test_the_library_is_listed_and_edited_without_a_player(lib, capsys):
    assert ctl(capsys, "library") == (0, {"ok": True, "pieces": [], "playlists": []})
    a, b = lib.save(RAIN, 1, "0.2.0"), lib.save(RAIN, 2, "0.2.0", name="Two")
    assert ctl(capsys, "library") == (0, {"ok": True, **shelf(lib)})
    for argv, playlists in [
        (("playlist-add", b.id, "Night work"), [("Night work", [b.id])]),
        (("playlist-add", a.id, "Night", "work"), [("Night work", [b.id, a.id])]),
        (("playlist-remove", b.id, "night work"), [("Night work", [a.id])]),
        (("rename", a.id, "New", "name"), [("Night work", [a.id])]),
        (("delete", a.id), [("Night work", [])]),
        (("playlist-delete", "Night work"), []),
    ]:
        code, data = ctl(capsys, *argv)
        assert code == 0 and data == {"ok": True, **shelf(lib)}
        assert [(p["name"], p["pieces"]) for p in data["playlists"]] == playlists
        if argv[0] == "rename":
            assert lib.get(a.id).name == "New name"
    assert [p.id for p in lib.pieces()] == [b.id]


def test_the_library_is_readable_in_a_terminal(lib, capsys):
    assert main(["ctl", "library"]) == 0
    assert capsys.readouterr().out == "no saved pieces\n"
    piece = lib.save(RAIN, 1, "0.2.0", playlist="Night")
    assert main(["ctl", "library"]) == 0
    assert capsys.readouterr().out == f"{piece.id}  Rain · {piece.style.summary()}\nNight: Rain\n"
    assert main(["ctl", "rename", piece.id, "New"]) == 0
    assert capsys.readouterr() == ("", "")
    assert main(["ctl", "delete", "nope"]) == 1
    assert capsys.readouterr() == ("", "gentle-stream: no saved piece has that id\n")


@pytest.mark.parametrize("argv", [
    ("library", "x"), ("play-piece",), ("play-piece", "a", "b"), ("play-playlist",), ("rename", "a"), ("delete",),
    ("playlist-add", "a"), ("playlist-remove", "a"), ("playlist-delete",), ("export", "a", "b"),
    ("delete", "a", "--playlist", "Night"), ("library", "--force"), ("save", "-o", "x.wav"), ("play", "--force"),
])
def test_wrong_arguments_change_nothing(lib, capsys, argv):
    lib.save(RAIN, 1, "0.2.0", playlist="Night")
    before = lib.path.read_bytes()
    code, data = ctl(capsys, *argv)
    assert code == 1 and data["error"]["code"] == "invalid_request"
    assert lib.path.read_bytes() == before


def test_library_failures_are_safe_envelopes(lib, capsys):
    for argv in (("rename", "nope", "x"), ("delete", "nope"), ("playlist-add", "nope", "Night"), ("play-piece", "nope"),
                 ("export", "nope")):
        assert ctl(capsys, *argv) == failure("not_found", "no saved piece has that id")
    for argv in (("playlist-delete", "nope"), ("play-playlist", "nope")):
        assert ctl(capsys, *argv) == failure("not_found", "no playlist has that name")
    lib.path.parent.mkdir(parents=True, exist_ok=True)
    lib.path.write_text("{broken")
    assert ctl(capsys, "library") == failure("unavailable", "the library cannot be read")
    assert main(["ctl", "library"]) == 1
    assert str(lib.path) in capsys.readouterr().err       # the terminal says which file to fix


# ------------------------------------------------------------ play
def test_play_piece_and_play_playlist_ask_the_player_for_the_saved_notes(audible, lib, capsys):
    a, b = lib.save(RAIN, 1, "0.2.0", playlist="Night"), lib.save(RAIN, 2, "0.2.0", name="B", playlist="Night")
    code, data = ctl(capsys, "play-piece", b.id)
    assert code == 0 and list(data) == ENVELOPE_KEYS
    code, data = ctl(capsys, "play-playlist", "night")
    assert code == 0 and list(data) == ENVELOPE_KEYS
    assert audible.requests == [
        ("play_piece", {"style": b.style.to_dict(), "seed": 2}),
        ("play_playlist", {"name": "Night", "pieces": [{"style": a.style.to_dict(), "seed": 1},
                                                       {"style": b.style.to_dict(), "seed": 2}]})]


def test_playing_needs_a_player_and_something_to_play(lib, capsys):
    piece = lib.save(RAIN, 1, "0.2.0", playlist="Night")
    assert ctl(capsys, "play-piece", piece.id) == failure("nothing_playing", "nothing is playing")
    assert ctl(capsys, "play-playlist", "Night") == failure("nothing_playing", "nothing is playing")
    lib.remove(piece.id, "Night")
    assert ctl(capsys, "play-playlist", "Night") == failure("invalid_request", "the playlist is empty")


def test_a_saved_piece_is_played_again_by_a_real_player(runtime, capsys):
    from gentle_stream import client

    player = client.ensure()
    first = player.request("state")["now"]
    code, saved = ctl(capsys, "save", "Keeper", "--playlist", "Night")
    assert code == 0 and saved["piece"]["seed"] == first["seed"]
    assert ctl(capsys, "next")[0] == 0
    wait_for(lambda: player.request("state")["now"]["seed"] != first["seed"])
    code, data = ctl(capsys, "play-piece", saved["piece"]["id"])
    assert code == 0 and data["name"] == "Keeper"
    wait_for(lambda: player.request("state")["now"]["seed"] == first["seed"])
    now = player.request("state")["now"]
    assert now["style"] == {**first["style"], "name": "Keeper"} and now["playlist"] is None
    assert ctl(capsys, "play-playlist", "Night")[0] == 0
    wait_for(lambda: player.request("state")["now"]["playlist"] == "Night")


# ------------------------------------------------------------ export
def test_an_export_is_the_piece_the_stream_plays_then_its_tail(short, lib):
    stream = Engine(seed=5)
    stream.queue_style(RAIN, 42)
    bars = np.concatenate([stream.render_bar() for _ in range(2)])
    piece = export.render(RAIN, 42)
    n = len(bars)
    assert np.array_equal(piece.audio[:n], bars)
    assert len(piece.audio) == n + int(export.TAIL_SECONDS * SR)
    tail = np.abs(piece.audio[n:])
    assert tail[:SR].max() > 0.01                         # the last notes ring on...
    assert tail[-1].max() == 0 and tail[-SR // 10:].max() < 0.001   # ...and fade to silence


def test_export_writes_a_saved_piece_without_a_player(short, lib, capsys, tmp_path):
    piece = lib.save(RAIN, 42, "0.2.0", name="a/b: Rain")
    code, data = ctl(capsys, "export", piece.id, "-o", "out.wav")
    sr, audio = wavfile.read(tmp_path / "out.wav")
    assert code == 0 and (sr, audio.dtype.name, audio.shape[1]) == (SR, "int16", 2)
    assert data == {"ok": True, "file": str(tmp_path / "out.wav"), "name": "a/b: Rain",
                    "seconds": round(len(audio) / SR, 2)}
    assert sorted(p.name for p in tmp_path.glob("*.wav")) == ["out.wav"] and not list(tmp_path.glob(".*"))
    assert main(["ctl", "export", piece.id]) == 0         # named after the piece, never outside this directory
    assert capsys.readouterr().out.startswith(f"wrote {tmp_path / 'a-b- Rain-42.wav'} · ")
    assert (tmp_path / "a-b- Rain-42.wav").exists()


def test_export_the_audible_piece_only_asks_the_player_what_it_is(short, audible, capsys, tmp_path):
    assert ctl(capsys, "export", "-o", "now.wav")[0] == 0
    assert [r[0] for r in audible.requests] == ["state"] and audible.detached
    _, audio = wavfile.read(tmp_path / "now.wav")
    expected = np.round(np.clip(export.render(RAIN, 42).audio, -1, 1) * 32767).astype(np.int16)
    assert np.array_equal(audio, expected)


def test_export_never_overwrites_unless_asked(short, audible, capsys, tmp_path, monkeypatch):
    out = tmp_path / "now.wav"
    out.write_bytes(b"mine")
    render = export.render
    monkeypatch.setattr(export, "render", lambda *a: pytest.fail("refused before the long render"))
    assert ctl(capsys, "export", "-o", "now.wav") == failure("exists", "the file already exists")
    assert ctl(capsys, "export", "-o", "missing/now.wav") == failure("unavailable", "the file cannot be written")

    def appears(*args):                                   # someone writes the file while the piece renders
        (tmp_path / "late.wav").write_bytes(b"theirs")
        return render(*args)
    monkeypatch.setattr(export, "render", appears)
    assert ctl(capsys, "export", "-o", "late.wav") == failure("exists", "the file already exists")
    assert out.read_bytes() == b"mine" and (tmp_path / "late.wav").read_bytes() == b"theirs"
    assert not list(tmp_path.glob(".*"))
    monkeypatch.setattr(export, "render", render)
    assert ctl(capsys, "export", "-o", "now.wav", "--force")[0] == 0
    assert wavfile.read(out)[0] == SR


def test_a_failed_export_leaves_the_old_file_and_no_scraps(short, audible, capsys, tmp_path, monkeypatch):
    out = tmp_path / "now.wav"
    out.write_bytes(b"mine")

    def full(*args):
        raise OSError("No space left on device")
    monkeypatch.setattr(os, "replace", full)
    assert ctl(capsys, "export", "-o", "now.wav", "--force") == failure("unavailable", "the file cannot be written")
    assert out.read_bytes() == b"mine" and not list(tmp_path.glob(".*"))


def test_help_lists_the_library_commands(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    for text in ("ctl save", "ctl library", "ctl play-piece", "ctl play-playlist", "ctl rename", "ctl delete",
                 "ctl playlist-add", "ctl playlist-remove", "ctl playlist-delete", "ctl export", "library.json"):
        assert text in out
