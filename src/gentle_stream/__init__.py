"""gentle-stream: real-time generative music in the terminal (14 genres, lo-fi by default), steered by moods that Gentle Shell interprets; `moment` renders finite pieces (epic, suspense) to WAV."""
from __future__ import annotations

import argparse
import json
import sys

CONTROLS = """controls:
  space    play / pause
  n        next piece with the same mood (another song: key, form, chords, melody and rhythm)
  /        describe a mood (feeling, concept, place...), Enter to send, Esc to leave
  m        choose the model Gentle Shell uses
  o        choose the audio output device (the music moves to it without restarting)
  s        save what is playing under a name (prompt and style)
  p        saved prompts: Enter applies one instantly, d deletes it
  + / -    volume up / down by 5%
  ↑ / ↓    volume up / down by 1%
  b        back: leave the app, the music keeps playing
  q        quit and stop the music

background playback:
  the music plays in a background player; gentle-stream attaches to it when it is already playing.
  gentle-stream ctl play|pause|toggle|next|stop|status|start|volume|mood controls it from any terminal
  (status prints one JSON line; start starts or attaches to the music; volume takes a whole percent 0-100,
  mood takes text: a new song is written for it, or the one playing changes when it only asks for that
  ("slower", "no drums"); the others exit 1 when nothing is playing; add --json to any ctl command for one
  machine envelope).

rhythm:
  gentle-stream ctl grooves        list the grooves (rhythmic bases) of the current genre; > marks the one playing
  gentle-stream ctl groove NAME    move the same piece to another groove at the next bar

saved pieces and playlists (a saved piece plays the same notes again; only save, play-piece, play-playlist and
an export of what is playing need the music on, and none of them starts it):
  gentle-stream ctl save [NAME] [--playlist NAME]    save the piece you are hearing
  gentle-stream ctl library                          list the saved pieces, with their ids, and the playlists
  gentle-stream ctl play-piece ID                    play a saved piece now; the next ones are new, with its mood
  gentle-stream ctl play-playlist NAME               play each of its pieces whole, in order and around again
  gentle-stream ctl rename ID NAME, ctl delete ID
  gentle-stream ctl playlist-add ID NAME, ctl playlist-remove ID NAME, ctl playlist-delete NAME
  gentle-stream ctl export [ID] [-o FILE] [--force]  write a saved piece, or the one you are hearing, to a WAV file
  They live in $XDG_CONFIG_HOME/gentle-stream/library.json (default ~/.config/gentle-stream/).

saved prompts live in $XDG_CONFIG_HOME/gentle-stream/presets.json (default ~/.config/gentle-stream/).

audio output:
  gentle-stream devices lists the output devices (* system default, > chosen output);
  --device NAME|INDEX (or the o key) plays on one of them: an index, a full name, or part of one name.
  The choice is remembered in $XDG_CONFIG_HOME/gentle-stream/audio.json; if that device is gone,
  the music plays on the system default and the status line says so.

moments (finite pieces rendered to a WAV file, no audio device needed):
  gentle-stream moment epic|suspense [--duration SECONDS] [--genre NAME] [--mood TEXT] [--seed N] [-o FILE]
  epic: a build, the hit at about two thirds, a final chord ringing out (announcement / trailer music);
  suspense: sustained tension, a short silence, then the reveal. See gentle-stream moment --help.

sampled instruments (optional):
  gentle-stream setup-samples downloads the FluidR3_GM soundfont (MIT, about 120 MB) once into the user cache;
  with FluidSynth installed it replaces the procedural instruments. Add --recorded to also download the
  recorded CC0 / public-domain instruments (about 760 MB, every file listed with its source and license in
  recorded/SOURCES.txt): a recording plays where one exists, the soundfont otherwise. Without --recorded the
  soundfont sounds as before. Nothing is downloaded otherwise."""


def _progress(done: int, total: int | None) -> None:
    mb = done / 1e6
    line = f"  {mb:6.1f} MB" if not total else f"  {100 * done // total:3d}%  {mb:6.1f} / {total / 1e6:.1f} MB"
    print("\r" + line, end="", flush=True)


def setup_samples(with_recorded: bool = False) -> int:
    """Install whatever is missing: the FluidR3_GM soundfont, then (opt-in) the recorded instruments."""
    from . import recorded, samples

    if (sf2 := samples.soundfont_path()) is not None:
        print(f"FluidR3_GM already installed: {sf2} (license: {sf2.parent / samples.LICENSES_NAME})")
    else:
        print(f"downloading FluidR3_GM (MIT, Frank Wen / Toby Smithe) from {samples.DEB_URL}")
        try:
            sf2 = samples.setup_samples(progress=_progress)
        except samples.SetupError as e:
            print()
            print(f"gentle-stream: setup-samples failed: {e}", file=sys.stderr)
            return 1
        print()
        print(f"installed {sf2} (SHA-256 verified; license: {sf2.parent / samples.LICENSES_NAME})")
    if not with_recorded:
        if recorded.installed(samples.cache_dir()) is None:
            print("optional: `gentle-stream setup-samples --recorded` also downloads recorded CC0 instruments "
                  "(about 760 MB)")
    elif (lib := recorded.installed(samples.cache_dir())) is not None:
        print(f"recorded instruments already installed: {lib} (sources: {lib / recorded.SOURCES})")
    else:
        print("downloading the recorded instruments (CC0 / public domain, about 760 MB)")
        try:
            lib = samples.setup_recorded(progress=_progress)
        except samples.SetupError as e:
            print()
            print(f"gentle-stream: setup-samples failed: {e}", file=sys.stderr)
            return 1
        print()
        print(f"installed the recorded instruments in {lib} (SHA-256 verified; CC0 / public domain, "
              f"every file with its source and license in {lib / recorded.SOURCES})")
    if samples.fluidsynth_module() is None:
        print("note: FluidSynth or pyfluidsynth is missing, so the procedural instruments stay in use "
              "(brew install fluid-synth; uv sync --extra samples)")
    return 0


MOMENT_HELP = """kinds:
  epic      announcement / trailer music: a build that rises into a roll, the hit at about two thirds of the
            duration, the climax and a final stinger chord that rings out
  suspense  sustained tension (pedal, ostinato, unresolved harmony), a short silence, then the reveal

The moment is rendered offline (no background player, no audio device) to a 16-bit stereo WAV, exactly
--duration seconds long and peaking at -1 dBFS; the tempo is chosen inside the genre's range so the hit lands on
a downbeat. Without --mood the kind's own style is used (epic: minor, ~120 bpm, bright; suspense: minor, slow,
dark); --mood is interpreted by Gentle Shell like in the app (--model and --gentle-shell go before `moment`), then
--genre, when given, wins. With the sampled instruments installed (setup-samples) they are used.

examples:
  gentle-stream moment epic
  gentle-stream moment epic --duration 15 --genre synthwave -o launch.wav
  gentle-stream moment suspense --duration 20 --mood "a door creaks open" --seed 7"""


def _duration(text: str) -> float:
    from .moments import MAX_SECONDS, MIN_SECONDS, check_seconds

    try:
        return check_seconds(float(text))
    except ValueError:   # not a number, or out of range
        raise argparse.ArgumentTypeError(f"duration must be between {MIN_SECONDS:g} and {MAX_SECONDS:g} "
                                         "seconds") from None


def _genre(text: str) -> str:
    from .genres import NAMES

    if text not in NAMES:
        raise argparse.ArgumentTypeError(f"unknown genre {text!r} (choose from {', '.join(NAMES)})")
    return text


def moment(args) -> int:
    import secrets
    from dataclasses import replace
    from pathlib import Path

    from . import moments

    style = moments.default_style(args.kind)
    if args.mood:
        from .bridge import GentleShell, InterpretError

        try:
            style = GentleShell(binary=args.gentle_shell, model=args.model).interpret(args.mood, style)
        except InterpretError as e:
            print(f"gentle-stream: cannot interpret the mood: {e}", file=sys.stderr)
            return 1
    if args.genre:
        style = replace(style, genre=args.genre)
    seed = secrets.randbelow(1_000_000) if args.seed is None else args.seed
    path = Path(args.output or f"{args.kind}-{seed}.wav").resolve()
    m = moments.render(args.kind, args.duration, style, seed)
    try:
        moments.write_wav(path, m)
    except OSError as e:
        print(f"gentle-stream: cannot write {path}: {e.strerror or e}", file=sys.stderr)
        return 1
    print(f"wrote {path} · {args.duration:g} s · {m.style.genre} · seed {seed} · {m.backend} · "
          f"{m.plan.bpm:.1f} bpm · hit at {m.plan.hit_seconds:.2f} s")
    return 0


def devices() -> int:
    from . import audio_devices

    try:
        outputs = audio_devices.output_devices()
    except audio_devices.DeviceError as e:
        print(f"gentle-stream: {e}", file=sys.stderr)
        return 1
    if not outputs:
        print("gentle-stream: no audio output device found", file=sys.stderr)
        return 1
    chosen = audio_devices.load_choice()
    for d in outputs:
        mark = ">" if chosen is not None and d.name.casefold() == chosen.casefold() else " "
        print(f"{mark} {d.index:>3}  {d.name}{' *' if d.default else ''}")
    print("* system default · > chosen output (remembered)")
    return 0

MOOD_MAX = 200   # Style clamps mood text to 200 characters


def _parse_volume(value: list[str]) -> int | None:
    """The ctl volume percent (a whole number 0-100), or None when the arguments are invalid."""
    if len(value) != 1:
        return None
    try:
        percent = int(value[0])
    except (TypeError, ValueError):
        return None
    return percent if 0 <= percent <= 100 else None


def _snapshot(state: dict, style: dict | None = None) -> dict:
    """One stable machine snapshot: the current parameters (the rendered style, overridable for a queued mood)."""
    style = state["style"] if style is None else style
    return {"ok": True, "running": True, "playing": bool(state["playing"]),
            "volume": round(float(state["volume"]) * 100), "name": style["name"], "genre": style["genre"],
            "mood": style["mood"]}


def _error(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


OLD_PLAYER = "the player is an older version: stop it and start it again"
# ctl actions on the library: their arguments, and how many they take (None: any number, joined into a name)
LIBRARY_ACTIONS = {
    "save": ("[NAME]", 0, None), "library": ("", 0, 0), "play-piece": ("ID", 1, 1), "play-playlist": ("NAME", 1, None),
    "rename": ("ID NAME", 2, None), "delete": ("ID", 1, 1), "playlist-add": ("ID NAME", 2, None),
    "playlist-remove": ("ID NAME", 2, None), "playlist-delete": ("NAME", 1, None), "export": ("[ID]", 0, 1),
}


def _audible() -> dict:
    """The player's `now`: the piece being heard, with its seed."""
    from .client import connect
    from .library import LibraryError

    player = connect()
    now = player.request("state")["now"]
    player.detach()
    if now.get("seed") is None:
        raise LibraryError("unavailable", OLD_PLAYER)
    return now


def _library(action: str, value: list[str], playlist: str | None, output: str | None,
             force: bool) -> tuple[dict, str | None]:
    """Run a ctl action on the library: its JSON envelope, and what a terminal shows instead."""
    from pathlib import Path

    from .client import connect
    from .library import Library, LibraryError
    from .style import Style

    shape, least, most = LIBRARY_ACTIONS[action]
    if len(value) < least or (most is not None and len(value) > most):
        raise LibraryError("invalid_request", f"usage: ctl {action} {shape}".rstrip())
    lib, text, piece = Library(), None, None
    if action in ("play-piece", "play-playlist"):
        if action == "play-piece":
            saved = lib.get(value[0])
            args = {"style": saved.style.to_dict(), "seed": saved.seed}
        else:
            name, pieces = lib.playlist(" ".join(value))
            if not pieces:
                raise LibraryError("invalid_request", "the playlist is empty")
            args = {"name": name, "pieces": [{"style": p.style.to_dict(), "seed": p.seed} for p in pieces]}
        player = connect()
        state = player.request(action.replace("-", "_"), **args)
        player.detach()
        return _snapshot(state), None
    if action == "export":
        if value:
            saved = lib.get(value[0])
            style, seed = saved.style, saved.seed
        else:
            now = _audible()
            style, seed = Style.from_dict(now["style"]), now["seed"]
        from .export import export   # imported late: only an export renders

        safe = "".join(c if c.isalnum() or c in " -_" else "-" for c in style.name)
        path = Path(output or f"{safe}-{seed}.wav").absolute()
        seconds = export(path, style, seed, force)
        return ({"ok": True, "file": str(path), "name": style.name, "seconds": round(seconds, 2)},
                f"wrote {path} · {seconds:.0f} s · {style.genre} · seed {seed}")
    if action == "save":
        now = _audible()
        piece = lib.save(Style.from_dict(now["style"]), now["seed"], now["engine"], " ".join(value) or None, playlist)
        text = f"saved “{piece.name}” ({piece.id})"
    elif action == "rename":
        lib.rename(value[0], " ".join(value[1:]))
    elif action == "delete":
        lib.delete(value[0])
    elif action == "playlist-add":
        lib.add(value[0], " ".join(value[1:]))
    elif action == "playlist-remove":
        lib.remove(value[0], " ".join(value[1:]))
    elif action == "playlist-delete":
        lib.delete_playlist(" ".join(value))
    pieces, playlists = lib.pieces(), lib.playlists()
    if action == "library":
        names = {p.id: p.name for p in pieces}
        text = "\n".join([f"{p.id}  {p.name} · {p.style.summary()}" for p in pieces]
                         + [f"{g.name}: {', '.join(names[i] for i in g.pieces)}" for g in playlists]) or "no saved pieces"
    return ({"ok": True, **({"piece": piece.to_dict()} if piece else {}), "pieces": [p.to_dict() for p in pieces],
             "playlists": [g.to_dict() for g in playlists]}, text)


def ctl(action: str, as_json: bool = False, value: list[str] | None = None,
        gentle_shell: str = "gentle-shell", model: str | None = None, playlist: str | None = None,
        output: str | None = None, force: bool = False) -> int:
    """Control the background player; with `--json`, print one machine envelope and exit non-zero on error."""
    value = list(value or [])

    def fail(code: str, message: str, legacy: str | None = None) -> int:
        if as_json:
            print(json.dumps(_error(code, message), ensure_ascii=False))
        else:
            print(f"gentle-stream: {legacy or message}", file=sys.stderr)
        return 1

    def ok(snapshot: dict, legacy: dict | None = None) -> int:
        if as_json:
            print(json.dumps(snapshot, ensure_ascii=False))
        elif legacy is not None:
            print(json.dumps(legacy, ensure_ascii=False))
        return 0

    if (playlist is not None and action != "save") or ((output is not None or force) and action != "export"):
        return fail("invalid_request", "--playlist goes with save, -o and --force with export")
    if action == "groove" and not value:
        return fail("invalid_request", "groove needs a name (see ctl grooves)")
    # Local validation: bad volume, mood or extra arguments never reach the player or the model.
    mood = None
    if action == "volume":
        percent = _parse_volume(value)
        if percent is None:
            return fail("invalid_request", "volume must be a whole number from 0 to 100")
    elif action == "mood":
        mood = " ".join(value).strip()
        if not mood:
            return fail("invalid_request", "mood needs some text")
        if len(mood) > MOOD_MAX:
            return fail("invalid_request", f"mood is too long ({MOOD_MAX} characters max)")
    elif value and action not in LIBRARY_ACTIONS and action != "groove":
        return fail("invalid_request", f"{action} takes no arguments")

    player = None
    try:
        from .client import NoPlayer, PlayerError, PlayerGone, connect, ensure
        from .library import LibraryError
        if action in LIBRARY_ACTIONS:
            envelope, text = _library(action, value, playlist, output, force)
            if text is not None and not as_json:
                print(text)
            return ok(envelope)
        player = ensure() if action == "start" else connect()
        if action in ("status", "start"):
            state = player.request("state")
            now = state["now"]["style"]
            legacy = {"running": True, "playing": bool(state["playing"]), "name": now["name"],
                      "genre": now["genre"], "mood": now["mood"]}
            player.detach()
            return ok(_snapshot(state), legacy)
        if action == "stop":
            player.close()
            return ok({"ok": True, "running": False})
        if action == "mood":
            from .bridge import GentleShell, InterpretError
            try:
                style, _ = GentleShell(binary=gentle_shell, model=model).compose(mood, player.style, player.recent)
            except InterpretError as e:
                player.detach()
                return fail("unavailable", "mood interpretation is unavailable", str(e))
            wanted = style.to_dict()
            state = player.request("set_style", style=wanted)
            player.detach()
            return ok(_snapshot(state, wanted))
        if action in ("grooves", "groove"):
            now = player.request("state")["now"]
            if now.get("grooves") is None:
                raise LibraryError("unavailable", OLD_PLAYER)
            current = now["groove"]
            if action == "groove":
                current = " ".join(value).lower()
                if current not in [g["name"] for g in now["grooves"]]:
                    raise LibraryError("not_found", "the current genre has no groove with that name")
                player.request("set_groove", groove=current)
            elif not as_json:
                for g in now["grooves"]:
                    print(f"{'>' if g['name'] == current else ' '} {g['name']}  {g['description']}")
            player.detach()
            return ok({"ok": True, "genre": now["style"]["genre"], "groove": current, "grooves": now["grooves"]})
        if action == "volume":
            state = player.request("set_volume", volume=percent / 100)
        else:
            state = player.request(action)
        player.detach()
        return ok(_snapshot(state))
    except LibraryError as e:
        return fail(e.code, str(e), e.detail)
    except NoPlayer:
        if action == "status":
            return ok({"ok": True, "running": False}, {"running": False})
        return fail("nothing_playing", "nothing is playing")
    except PlayerGone:
        return fail("nothing_playing", "nothing is playing")
    except PlayerError as e:
        return fail("unavailable", "the player is unavailable", str(e))
    except Exception:
        # A malformed answer, a wrong state shape, or anything else unexpected must never leak a
        # traceback, path or secret into the machine envelope; legacy keeps the raw error.
        if as_json:
            if player is not None:
                player.detach()
            return fail("unavailable", "unexpected error from the player")
        raise


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["daemon"]:   # the background player, started by the TUI; not listed in --help
        from .daemon import main as daemon_main

        return daemon_main(argv[1:])
    ap = argparse.ArgumentParser(prog="gentle-stream", description=__doc__, epilog=CONTROLS,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="model Gentle Shell uses to interpret moods, as provider/id "
                                    "(default: Gentle Shell's default model)")
    ap.add_argument("--mood", help="mood to interpret as soon as the app starts")
    ap.add_argument("--gentle-shell", default="gentle-shell", metavar="PATH",
                    help="gentle-shell executable (default: %(default)s)")
    ap.add_argument("--device", metavar="NAME|INDEX",
                    help="audio output device to play on, remembered for next time (see `gentle-stream devices`)")
    sub = ap.add_subparsers(dest="command", metavar="command")
    setup = sub.add_parser("setup-samples", help="download the FluidR3_GM soundfont (MIT) once; "
                                                 "--recorded adds recorded CC0 instruments")
    setup.add_argument("--recorded", action="store_true",
                       help="also download the recorded CC0 / public-domain instruments (about 760 MB)")
    sub.add_parser("devices", help="list the audio output devices")
    ctl_parser = sub.add_parser("ctl", help="control the music playing in the background")
    ctl_parser.add_argument("action",
                            choices=("play", "pause", "toggle", "next", "stop", "status", "start", "volume", "mood", "grooves", "groove",
                                     *LIBRARY_ACTIONS))
    ctl_parser.add_argument("--json", action="store_true", dest="as_json",
                            help="print one JSON envelope (ok/error) for machines")
    ctl_parser.add_argument("value", nargs="*", metavar="ARG",
                            help="volume: a whole percent 0-100; mood: the text to interpret; groove: NAME; "
                                 + "; ".join(f"{a}: {s[0]}" for a, s in LIBRARY_ACTIONS.items() if s[0]))
    ctl_parser.add_argument("--playlist", metavar="NAME", help="save: also add the piece to this playlist")
    ctl_parser.add_argument("-o", dest="output", metavar="FILE",
                            help="export: output WAV (default: <name>-<seed>.wav here)")
    ctl_parser.add_argument("--force", action="store_true", help="export: replace a file that already exists")
    mom = sub.add_parser("moment", help="render a finite piece for a moment (epic, suspense) to a WAV file",
                         description="Render music for a moment: a finite piece with an arc and an exact duration.",
                         epilog=MOMENT_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    mom.add_argument("kind", choices=("epic", "suspense"), help="epic (announcement) or suspense (reveal)")
    mom.add_argument("--duration", type=_duration, default=30.0, metavar="SECONDS",
                     help="length in seconds, 5-300 (default: %(default)g)")
    mom.add_argument("--genre", type=_genre, metavar="NAME",
                     help="any genre of the stream (default: orchestral, or the mood's genre with --mood)")
    mom.add_argument("--mood", metavar="TEXT", help="describe the moment; Gentle Shell turns it into the style")
    mom.add_argument("--seed", type=int, metavar="N", help="the same seed renders the same piece (default: random)")
    mom.add_argument("-o", dest="output", metavar="FILE", help="output WAV (default: <kind>-<seed>.wav here)")
    args = ap.parse_args(argv)
    if args.command == "moment":
        return moment(args)
    if args.command == "ctl":
        return ctl(args.action, args.as_json, args.value, args.gentle_shell, args.model, args.playlist,
                   args.output, args.force)
    if args.command == "devices":
        return devices()
    if args.command == "setup-samples":
        return setup_samples(with_recorded=args.recorded)

    from . import audio_devices
    from .app import StreamApp
    from .bridge import GentleShell
    from .client import AudioError, PlayerError, PlayerGone, ensure

    device = None
    if args.device is not None:   # checked before anything starts, so a typo never leaves a player behind
        try:
            device = audio_devices.resolve(args.device, audio_devices.output_devices())
        except audio_devices.DeviceError as e:
            print(f"gentle-stream: {e}", file=sys.stderr)
            return 1
    try:
        player = ensure()   # attach to the music already playing, or start the background player
    except AudioError as e:  # PortAudio missing, no output device, device busy...
        print(f"gentle-stream: cannot open the audio output: {e}", file=sys.stderr)
        return 1
    except PlayerError as e:
        print(f"gentle-stream: {e}", file=sys.stderr)
        return 1
    if device is not None:
        try:
            player.set_device(device.index)
        except (PlayerError, PlayerGone) as e:   # the music keeps playing on the device it was using
            print(f"gentle-stream: {e}", file=sys.stderr)
            player.detach()
            return 1
    StreamApp(player, GentleShell(binary=args.gentle_shell, model=args.model), initial_mood=args.mood).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
