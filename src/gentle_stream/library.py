"""The library: saved pieces and named playlists of them, in one JSON file beside the saved prompts.

A saved prompt (`presets`) keeps a style, so it plays a new piece every time; a saved piece also keeps the seed, so it
plays the same notes again. The file is `$XDG_CONFIG_HOME/gentle-stream/library.json` (default `~/.config/...`):

    {"version": 1,
     "pieces": [{"id": "...", "name": "...", "mood": "...", "style": {...}, "seed": 7, "engine": "0.2.0",
                 "saved_at": "..."}],
     "playlists": [{"name": "...", "pieces": ["<piece id>", ...]}]}

Every call reads the file, and every change holds a lock from the read to the atomic write, so several processes
never lose each other's changes. A damaged file is reported and never overwritten. Fields this version does not know
are kept.
"""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import presets
from .style import Style, is_seed

VERSION = 1


class LibraryError(Exception):
    """A request the library cannot fulfil. The message is fixed text, safe for machines; `detail` adds the path or
    the cause for the terminal. `code`: not_found, invalid_request, exists (an export) or unavailable."""

    def __init__(self, code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Piece:
    id: str
    name: str
    mood: str
    style: Style    # named after the piece, so the track shows the saved name
    seed: int
    engine: str     # the version that composed it
    saved_at: str   # ISO 8601, UTC

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "mood": self.mood, "style": self.style.to_dict(),
                "seed": self.seed, "engine": self.engine, "saved_at": self.saved_at}


@dataclass(frozen=True)
class Playlist:
    name: str
    pieces: tuple[str, ...]   # piece ids, in playing order

    def to_dict(self) -> dict:
        return {"name": self.name, "pieces": list(self.pieces)}


def default_path() -> Path:
    return presets.default_path().with_name("library.json")


def _name(name: str) -> str:
    try:
        return presets.normalize_name(name)
    except presets.PresetError as e:
        raise LibraryError("invalid_request", str(e)) from None


def _key(name: str) -> str:
    return " ".join(str(name).split()).casefold()


def _piece(entry) -> Piece:
    preset = presets._parse(entry)   # the same name, mood and style rules as a saved prompt
    if preset is None or not isinstance(entry.get("id"), str) or not is_seed(entry.get("seed")):
        raise ValueError("invalid saved piece")
    engine = entry.get("engine")
    return Piece(entry["id"], preset.name, preset.mood, preset.style, entry["seed"],
                 engine if isinstance(engine, str) else "", preset.saved_at)


def _check(data) -> None:
    """Raise ValueError unless every entry of the file can be read."""
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != VERSION:
        raise ValueError("unexpected format or version")
    if not isinstance(data.get("pieces"), list) or not isinstance(data.get("playlists"), list):
        raise ValueError("expected lists of pieces and playlists")
    ids = [_piece(entry).id for entry in data["pieces"]]
    names = []
    for group in data["playlists"]:
        if (not isinstance(group, dict) or not isinstance(group.get("name"), str)
                or not isinstance(group.get("pieces"), list) or not all(isinstance(i, str) for i in group["pieces"])):
            raise ValueError("invalid playlist")
        names.append(_key(group["name"]))
    if len(set(ids)) < len(ids) or len(set(names)) < len(names):
        raise ValueError("duplicate piece or playlist")


def _find_piece(data: dict, id: str) -> dict:
    for entry in data["pieces"]:
        if entry["id"] == id:
            return entry
    raise LibraryError("not_found", "no saved piece has that id")


def _find_playlist(data: dict, name: str) -> dict:
    for group in data["playlists"]:
        if _key(group["name"]) == _key(name):
            return group
    raise LibraryError("not_found", "no playlist has that name")


def _append(data: dict, id: str, playlist: str) -> None:
    """Add a piece at the end of `playlist`, creating it; a piece already there stays where it is."""
    try:
        group = _find_playlist(data, playlist)
    except LibraryError:
        group = {"name": _name(playlist), "pieces": []}
        data["playlists"].append(group)
    if id not in group["pieces"]:
        group["pieces"].append(id)


class Library:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else default_path()

    # ------------------------------------------------------------ file
    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            _check(data)
        except FileNotFoundError:
            return {"version": VERSION, "pieces": [], "playlists": []}
        except (OSError, ValueError, OverflowError) as e:   # ValueError: also bad JSON and bad UTF-8
            raise LibraryError("unavailable", "the library cannot be read",
                               f"cannot read {self.path}: {e}; fix or move the file") from e
        return data

    @contextmanager
    def _change(self) -> Iterator[dict]:
        """The file's data, written back unless the block raises; other processes wait for their turn."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # the lock is a file of its own: the library is replaced on every write
            lock = os.open(self.path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as e:
            raise self._unwritable(e) from e
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self._read()
            yield data
            self._write(data)
        finally:
            os.close(lock)

    def _write(self, data: dict) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".library-", suffix=".tmp")   # 0600
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                    f.write("\n")
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        except OSError as e:
            raise self._unwritable(e) from e

    def _unwritable(self, e: OSError) -> LibraryError:
        return LibraryError("unavailable", "the library cannot be written", f"cannot write {self.path}: {e}")

    # ------------------------------------------------------------ read
    def pieces(self) -> list[Piece]:
        """Every saved piece, in the order they were saved."""
        return [_piece(entry) for entry in self._read()["pieces"]]

    def playlists(self) -> list[Playlist]:
        """Every playlist, in the order they were created, with the pieces that are still saved."""
        data = self._read()
        saved = {entry["id"] for entry in data["pieces"]}
        return [Playlist(g["name"], tuple(i for i in g["pieces"] if i in saved)) for g in data["playlists"]]

    def get(self, id: str) -> Piece:
        return _piece(_find_piece(self._read(), id))

    def playlist(self, name: str) -> tuple[str, list[Piece]]:
        """A playlist's name as it was created, and its pieces in order."""
        data = self._read()
        group = _find_playlist(data, name)
        saved = {entry["id"]: entry for entry in data["pieces"]}
        return group["name"], [_piece(saved[i]) for i in group["pieces"] if i in saved]

    # ------------------------------------------------------------ change
    def save(self, style: Style, seed: int, engine: str, name: str | None = None,
             playlist: str | None = None) -> Piece:
        """Save the piece `style` and `seed` give, named `name` or like the style, and add it to `playlist`."""
        entry = {"id": secrets.token_hex(6), "name": _name(style.name if name is None else name), "mood": style.mood,
                 "style": style.to_dict(), "seed": seed, "engine": engine,
                 "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        entry["style"]["name"] = entry["name"]
        with self._change() as data:
            data["pieces"].append(entry)
            if playlist is not None:
                _append(data, entry["id"], playlist)
        return _piece(entry)

    def rename(self, id: str, name: str) -> None:
        name = _name(name)
        with self._change() as data:
            entry = _find_piece(data, id)
            entry["name"] = entry["style"]["name"] = name

    def delete(self, id: str) -> None:
        """Delete a saved piece, also from every playlist."""
        with self._change() as data:
            data["pieces"].remove(_find_piece(data, id))
            for group in data["playlists"]:
                group["pieces"] = [i for i in group["pieces"] if i != id]

    def add(self, id: str, playlist: str) -> None:
        """Add a saved piece at the end of `playlist`, creating it when it is new."""
        with self._change() as data:
            _append(data, _find_piece(data, id)["id"], playlist)

    def remove(self, id: str, playlist: str) -> None:
        """Take a piece out of `playlist`; it stays saved, and an emptied playlist stays too."""
        with self._change() as data:
            group = _find_playlist(data, playlist)
            if id not in group["pieces"]:
                raise LibraryError("not_found", "that piece is not in the playlist")
            group["pieces"].remove(id)

    def delete_playlist(self, name: str) -> None:
        """Delete a playlist; its pieces stay saved."""
        with self._change() as data:
            data["playlists"].remove(_find_playlist(data, name))
