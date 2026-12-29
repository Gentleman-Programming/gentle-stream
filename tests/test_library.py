"""The library file: saved pieces and named playlists of them."""
import json
import multiprocessing
import stat

import pytest

from gentle_stream import library as module
from gentle_stream.library import Library, LibraryError
from gentle_stream.presets import NAME_MAX, PresetStore
from gentle_stream.style import Style

RAIN = Style(name="Rain", mood="rainy night", key="F", bpm=80, progression=(1, 4, 7, 3))


@pytest.fixture
def lib(tmp_path):
    return Library(tmp_path / "library.json")


def raw(lib):
    return json.loads(lib.path.read_text())


def code(error):
    return error.value.code


def test_a_missing_library_is_empty_and_lives_beside_the_presets(monkeypatch, tmp_path, lib):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert Library().path == PresetStore().path.with_name("library.json")
    assert lib.pieces() == [] and lib.playlists() == []
    assert not lib.path.exists()


def test_a_saved_piece_keeps_what_plays_the_same_notes_again(lib):
    piece = lib.save(RAIN, 42, "0.2.0")
    assert (piece.name, piece.mood, piece.style, piece.seed, piece.engine) == \
           ("Rain", "rainy night", RAIN, 42, "0.2.0")
    assert piece.id and piece.saved_at.endswith("+00:00")
    assert Library(lib.path).pieces() == [piece] == [lib.get(piece.id)]
    assert raw(lib)["version"] == 1
    assert piece.to_dict() == raw(lib)["pieces"][0]


def test_a_given_name_is_the_one_shown_and_names_may_repeat(lib):
    a, b = lib.save(RAIN, 1, "0.2.0", name="  Late   café "), lib.save(RAIN, 2, "0.2.0", name="Late café")
    assert a.name == a.style.name == b.name == "Late café" and a.id != b.id
    assert [p.seed for p in lib.pieces()] == [1, 2]       # in the order they were saved


def test_the_file_is_private_and_written_atomically(lib, monkeypatch):
    lib.save(RAIN, 1, "0.2.0")
    assert stat.S_IMODE(lib.path.stat().st_mode) == 0o600
    before = lib.path.read_bytes()

    def fail(*args):
        raise OSError("simulated replace failure")
    monkeypatch.setattr(module.os, "replace", fail)
    with pytest.raises(LibraryError) as error:
        lib.save(RAIN, 2, "0.2.0")
    assert code(error) == "unavailable" and "simulated replace failure" in error.value.detail
    assert lib.path.read_bytes() == before and not list(lib.path.parent.glob("*.tmp"))


def test_playlists_keep_the_order_pieces_were_added_in(lib):
    b = lib.save(RAIN, 1, "0.2.0", name="B", playlist=" Night   café ")   # created by its first piece
    a = lib.save(RAIN, 2, "0.2.0", name="A")
    lib.add(a.id, "NIGHT CAFÉ")
    lib.add(b.id, "Night café")                                          # already there: stays where it was
    assert [(p.name, p.pieces) for p in lib.playlists()] == [("Night café", (b.id, a.id))]
    assert lib.playlist("night café") == ("Night café", [b, a])
    lib.add(a.id, "Other")
    lib.remove(b.id, "night café")
    assert [(p.name, p.pieces) for p in lib.playlists()] == [("Night café", (a.id,)), ("Other", (a.id,))]
    assert len(lib.pieces()) == 2                                        # still saved
    lib.remove(a.id, "Night café")
    assert lib.playlist("Night café") == ("Night café", [])              # an emptied playlist stays
    lib.delete_playlist("NIGHT café")
    assert [p.name for p in lib.playlists()] == ["Other"] and len(lib.pieces()) == 2


def test_rename_and_delete_a_piece(lib):
    a, b = lib.save(RAIN, 1, "0.2.0", playlist="Night"), lib.save(RAIN, 2, "0.2.0", playlist="Night")
    lib.rename(a.id, " Quiet  rain ")
    assert lib.get(a.id).name == lib.get(a.id).style.name == "Quiet rain" and lib.get(a.id).seed == 1
    lib.delete(a.id)
    assert lib.pieces() == [b] and lib.playlists()[0].pieces == (b.id,)   # gone from its playlists too


@pytest.mark.parametrize("change", [
    lambda lib, i: lib.get("nope"), lambda lib, i: lib.rename("nope", "x"), lambda lib, i: lib.delete("nope"),
    lambda lib, i: lib.add("nope", "Night"), lambda lib, i: lib.add("nope", "New"),
    lambda lib, i: lib.remove("nope", "Night"), lambda lib, i: lib.remove(i, "nope"),
    lambda lib, i: lib.playlist("nope"), lambda lib, i: lib.delete_playlist("nope"),
])
def test_an_unknown_piece_or_playlist_changes_nothing(lib, change):
    piece = lib.save(RAIN, 1, "0.2.0", playlist="Night")
    before = lib.path.read_bytes()
    with pytest.raises(LibraryError) as error:
        change(lib, piece.id)
    assert code(error) == "not_found" and lib.path.read_bytes() == before


@pytest.mark.parametrize("name", ["  ", "x" * (NAME_MAX + 1)])
def test_a_bad_name_changes_nothing(lib, name):
    piece = lib.save(RAIN, 1, "0.2.0")
    before = lib.path.read_bytes()
    for change in (lambda: lib.save(RAIN, 2, "0.2.0", name=name), lambda: lib.rename(piece.id, name),
                   lambda: lib.save(RAIN, 2, "0.2.0", playlist=name), lambda: lib.add(piece.id, name)):
        with pytest.raises(LibraryError) as error:
            change()
        assert code(error) == "invalid_request" and lib.path.read_bytes() == before


PIECE = '{"id":"a","name":"Rain","style":{},"seed":1}'


@pytest.mark.parametrize("damaged", [
    "{broken", "[]", '{"version":2,"pieces":[],"playlists":[]}', '{"version":1,"pieces":{},"playlists":[]}',
    '{"version":1,"pieces":[]}', '{"version":1,"pieces":[{"id":"a"}],"playlists":[]}',
    '{"version":1,"pieces":[{"id":"a","name":"Rain","style":{},"seed":"1"}],"playlists":[]}',
    f'{{"version":1,"pieces":[{PIECE},{PIECE}],"playlists":[]}}',
    '{"version":1,"pieces":[],"playlists":[{"name":"Bad"}]}',
    '{"version":1,"pieces":[],"playlists":[{"name":"Bad","pieces":[]},{"name":"bad","pieces":[]}]}'])
def test_a_damaged_file_is_reported_and_never_overwritten(lib, damaged):
    lib.path.write_text(damaged)
    for use in (lib.pieces, lib.playlists, lambda: lib.save(RAIN, 1, "0.2.0"), lambda: lib.delete("a"),
                lambda: lib.delete_playlist("Bad")):
        with pytest.raises(LibraryError) as error:
            use()
        assert code(error) == "unavailable"
        assert str(lib.path) in error.value.detail and str(lib.path) not in str(error.value)
    assert lib.path.read_text() == damaged


def test_unknown_fields_survive_every_change(lib):
    piece = lib.save(RAIN, 1, "0.2.0", playlist="Night")
    data = raw(lib)
    data["theme"] = "dark"
    data["pieces"][0]["stars"] = 5
    data["pieces"][0]["style"]["future"] = [1]
    data["playlists"][0]["cover"] = "moon.png"
    lib.path.write_text(json.dumps(data))
    lib.rename(piece.id, "Renamed")
    lib.save(RAIN, 2, "0.2.0", playlist="Night")
    data = raw(lib)
    assert (data["theme"], data["pieces"][0]["stars"], data["pieces"][0]["style"]["future"],
            data["playlists"][0]["cover"]) == ("dark", 5, [1], "moon.png")
    assert lib.get(piece.id).style.key == "F"


def test_a_hand_edited_style_still_yields_a_playable_one(lib):
    piece = lib.save(RAIN, 1, "0.2.0")
    data = raw(lib)
    data["pieces"][0]["style"].update(bpm=999, key="H")
    lib.path.write_text(json.dumps(data))
    assert (lib.get(piece.id).style.bpm, lib.get(piece.id).style.key) == (140, "D")


def test_the_saved_prompts_are_never_touched(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    presets = PresetStore()
    presets.save("Old", Style())
    before = presets.path.read_bytes()
    Library().delete(Library().save(RAIN, 1, "0.2.0", playlist="Night").id)
    assert presets.path.read_bytes() == before and [p.name for p in presets.list()] == ["Old"]


def _save_many(path, first):
    for i in range(first, first + 25):
        Library(path).save(RAIN, i, "0.2.0", playlist="Night")


def test_two_processes_never_lose_each_others_changes(lib):
    ctx = multiprocessing.get_context("spawn")
    writers = [ctx.Process(target=_save_many, args=(lib.path, first)) for first in (0, 100)]
    for w in writers:
        w.start()
    for w in writers:
        w.join(60)
    assert [w.exitcode for w in writers] == [0, 0]
    assert sorted(p.seed for p in lib.pieces()) == [*range(25), *range(100, 125)]
    assert len(lib.playlists()[0].pieces) == 50
