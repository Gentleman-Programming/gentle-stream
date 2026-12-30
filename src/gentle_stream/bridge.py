"""Mood interpretation through Gentle Shell.

Runs `gentle-shell -- -p --mode json` non-interactively (no session, no tools, no context files) with the model the
person chose, asks for a JSON object describing the music, and validates it into a `Style`. The JSONL events also
carry the token usage and cost of the call.

`compose` is what a listener's request gets: for new music the model writes a song (`song.Song`) and never sees the
current parameters as something to keep; an adjustment ("slower", "no drums") changes only what it names, on the song
playing. `interpret` only asks for the parameters around a base: the moments, which bring their own form.
"""
from __future__ import annotations

import json
import os
import random
import re
import signal
import subprocess
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

import numpy as np

from .genres import NAMES as GENRE_NAMES, REGISTRY
from .song import COMPS, Song
from .songwriter import write_song
from .style import CHORD_INSTRUMENTS, DRUMS, KEYS, LEAD_INSTRUMENTS, MODES, Style, groove_names, valid_groove

QUIET_FLAGS = ("--no-session", "-nt", "-ns", "-np", "-nc", "--no-mcp", "--no-themes", "--no-skill-registry")

PROMPT = """You are the composer of an endless, real-time generative music stream (lo-fi by default).
Translate the listener's request (a feeling, a concept, a place, a scene; any language) into musical parameters.
The music is always newly and originally composed: never reproduce existing melodies, songs, riffs or soundtracks,
even when the request names one; capture only its general feel (genre, tempo, colour, energy).

Listener request: {mood}

Current parameters:
{current}
Keep what the request does not ask to change, except the tempo and rhythm ("bpm", "swing", "drums", "groove"): they
follow the mood of the request. For a new mood choose a groove different from the current one, so the rhythm really
changes, unless the request asks to keep the rhythm: then repeat the current groove.

Reply with ONLY one JSON object, no prose, with exactly these fields:
- "name": short evocative track title (max 4 words)
- "genre": one of {genre_names} (see Genres below)
- "key": one of {keys}
- "mode": one of {modes}
- "bpm": number 50-140
- "progression": 4 scale degrees (integers 1-7) that fit the mode and the feeling
- "chords": one of {chords}
- "lead": one of {leads}
- "drums": one of {drums}
- "groove": the rhythmic base, one of the grooves listed for the genre you chose ("" when it lists none)
- "energy": 0-1 (drum and re-hit intensity)
- "brightness": 0-1 (0 dark muffled tape, 1 open and clear)
- "swing": 0-0.3
- "vinyl": 0-1 (crackle)
- "space": 0-1 (room size)
- "lead_density": 0-1 (how often the melody plays)

Genres (lofi is the default: change the genre only when the request suggests another one, by naming it or by a
style, era, instrument or scene that clearly belongs to it; a request that only adjusts the music keeps the
current genre). "chords" and "lead" are tone colours each genre plays its own way:
{genres}
"""


SONG_PROMPT = """You are the composer of an endless music stream. A listener asks for something (a feeling, a place, a
scene, a change; any language). Listener request: {mood}

First decide which of the two it is, and reply with ONLY one JSON object, no prose:

1. "adjust": the request changes the song that is playing ("slower", "no drums", "more piano", "darker") and asks for
no other music. Reply {{"kind": "adjust"}} plus ONLY the fields that change, with their new values, out of: bpm, key,
mode, genre, chords, lead, drums, energy, brightness, swing, vinyl, space, groove. Now playing: {current}

2. "new": anything else (a mood, a scene, an activity, a genre). Write a new, original song for THIS request, from
scratch: its key, tempo, form and melody are chosen for it. Never quote or imitate an existing tune, song or riff,
even when the request names one: only its general feel. A listener must hear at once that it is not one of the last
songs; take another key, tempo, form, chord line, melody, beat and comp than these:
{recent}
A starting point for this one, unless the request or the mood asks otherwise:
{spark}
Fields of a new song (the listener is waiting: minified JSON, nothing superfluous):
- "kind": "new"; "name": evocative title, max 4 words
- "genre": {genre_names}. Keep {genre} unless the request names or clearly suggests another one
- "key": {keys}; "mode": {modes}; "bpm": 50-140
- "chords": {chords}; "lead": {leads} (tone colours, see Genres); "drums": {drums}
- "energy", "brightness", "vinyl" (crackle), "space" (room): 0-1; "swing": 0-0.3
- "song": the score, all in 4/4:
  - "form": 5 to 7 sections in order, each "name part bars energy layers": part A, B or C; bars 2-16 (2-4 without l); energy 0-1;
    layers are the letters of what plays: c chords, b bass, d drums, l lead. Not every song opens with an intro.
  - "A" and "B" (a third, "C", only when the song needs it): parts that differ in chords, rhythm and melody, each with:
    - "chords": 2 to 6 of degree-colour:beats. Degree 1-7; colour 7, 9, add9, sus, dom (major with minor seventh) or none;
      beats 2, 4, 6 or 8: let some chords move faster than others. 6-7/3 puts the chord's third in the bass.
    - "melody": step:beats in order, r is a rest. Step 1 is the tonic, 8 the one above, 0 the note below 1; beats
      0.25 to 4. One phrase of 2, 3 or 4 bars (4 beats each), 6 to 16 notes. Make it singable: a short motif that comes back
      changed, mostly steps with a leap or two, long notes, rests to breathe, and an end that settles.
    - "register": low, mid or high
    - "bass": 1 or 2 bars of tone:beats: 1 root, 3, 5, 7, 8 octave, a approach to the next chord, r rest
    - "comp": how the chords are played: {comps}; then, if you like, where: 16 steps, x plays, . does not
    - drums: "kick", "snare", "rim", "hat", "shaker", "conga": 16 steps of a bar (12 for triplets): X accent, x hit,
      o ghost, . nothing. Or "groove": one of the genre's grooves.

The notation only, one part (never reuse its notes, form or rhythm):
{example}

Genres, and what each one plays of a song:
{genres}
"""


# how a melody may open: one is drawn per request, because a model left alone writes the same tune every time
GESTURES = ("opens with a leap up and comes down by step", "starts off the beat and climbs", "falls slowly from its highest note",
            "repeats one note before it moves", "turns around one note", "drops a wide interval and climbs back",
            "is a short call and a longer reply", "moves in long notes, with one quick turn", "groups three quick notes against the beat",
            "rises in broken-chord steps", "leaves the first beat empty in every bar")
OPENINGS = ("with the whole band at once", "with drums and bass alone", "with the melody over bare chords", "with B, the hook",
            "with chords alone, two bars", "with bass and chords, no drums for a whole theme")


def _spark(recent: Iterable[str], rng: np.random.Generator) -> str:
    """Keys, a gesture, a phrase length and an opening chord drawn for one request, in keys not heard lately."""
    fresh = [k for k in KEYS if not any(f" {k} " in line for line in recent)]
    keys = rng.choice(fresh, 3, replace=False)
    return (f"the song opens {rng.choice(OPENINGS)}; its main sections last {rng.choice([4, 6, 8, 8, 12, 16])} bars; "
            f"key {', '.join(keys[:2])} or {keys[2]}; the melody of A {rng.choice(GESTURES)}, from step "
            f"{rng.choice([1, 2, 3, 5, 6, 7, 8])}, in phrases of {rng.choice([2, 3, 4, 4, 4])} bars; the chords of A start on degree "
            f"{rng.choice([1, 1, 2, 3, 4, 6])}")


def genre_lines(songs: bool = False) -> str:
    """One line per registered genre: description, tempo and mode hints, what the tone colours mean and, for a
    prompt about `songs`, what the genre plays of one."""
    lines = []
    for name, g in REGISTRY.items():
        colours = ", ".join(f"{k} = {v}" for k, v in g.voices.items())
        lines.append(f"- {name}: {g.description} (typical bpm {g.bpm[0]}-{g.bpm[1]}; modes {', '.join(g.modes)}; "
                     f"{colours})")
        if g.grooves:
            lines.append("  grooves: " + "; ".join(f"{k} = {v.description}" for k, v in g.grooves.items()))
        if songs:
            lines.append(f"  plays {g.plays_song}")
    return "\n".join(lines)


# what an adjustment may change on the song playing
ADJUSTABLE = ("bpm", "key", "mode", "genre", "chords", "lead", "drums", "energy", "brightness", "swing", "vinyl", "space",
              "lead_density", "groove")


class InterpretError(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    """Tokens and cost (USD, as reported by Gentle Shell) of one or more model calls."""
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    total: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: Usage) -> Usage:
        return Usage(self.input + other.input, self.output + other.output, self.cache_read + other.cache_read,
                     self.cache_write + other.cache_write, self.total + other.total, self.cost_usd + other.cost_usd)

    def format(self) -> str:
        if self.total >= 1_000_000:
            tokens = f"{self.total / 1_000_000:.3g}M"
        elif self.total >= 1000:
            tokens = f"{self.total / 1000:.1f}k"
        else:
            tokens = str(self.total)
        return f"{tokens} tokens · ${self.cost_usd:.4f}"

    @classmethod
    def from_event(cls, usage: dict) -> Usage:
        cost = usage.get("cost") or {}
        return cls(input=int(usage.get("input") or 0), output=int(usage.get("output") or 0),
                   cache_read=int(usage.get("cacheRead") or 0), cache_write=int(usage.get("cacheWrite") or 0),
                   total=int(usage.get("totalTokens") or 0), cost_usd=float(cost.get("total") or 0.0))


def parse_output(stdout: str) -> tuple[str, Usage | None]:
    """The answer text and usage of the last assistant message in `--mode json` output.

    Output that is not JSONL (an older Gentle Shell) is the answer itself, with unknown usage.
    """
    message = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return stdout, None
        if (isinstance(event, dict) and event.get("type") == "message_end"
                and isinstance(event.get("message"), dict) and event["message"].get("role") == "assistant"):
            message = event["message"]
    if message is None:
        return stdout, None
    if message.get("stopReason") == "error" and message.get("errorMessage"):
        raise InterpretError(str(message["errorMessage"]).strip().splitlines()[-1])
    content = message.get("content")
    if isinstance(content, str):
        text = content
    else:
        text = "".join(p.get("text", "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text")
    usage = message.get("usage")
    return text, Usage.from_event(usage) if isinstance(usage, dict) else None


def extract_json(text: str) -> dict:
    """Return the first JSON object found in `text` (bare, fenced, or surrounded by prose)."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    raise InterpretError("the model answered with no JSON object")


@dataclass
class GentleShell:
    binary: str = "gentle-shell"
    model: str | None = None
    timeout: float = 120.0
    _procs: set = field(default_factory=set, init=False, repr=False)
    _cancelled: set = field(default_factory=set, init=False, repr=False)
    _procs_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def _run(self, args: list[str]) -> str:
        try:
            # own process group: gentle-shell is a launcher that spawns pi, and cancel() must stop both
            proc = subprocess.Popen([self.binary, "--", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    stdin=subprocess.DEVNULL, text=True, start_new_session=True)
        except FileNotFoundError:
            raise InterpretError(f"{self.binary} not found: install Gentle Shell or pass --gentle-shell") from None
        with self._procs_lock:
            self._procs.add(proc)
        try:
            stdout, stderr = proc.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            self._kill(proc)
            proc.communicate()
            raise InterpretError(f"gentle-shell timed out after {self.timeout:g}s") from None
        finally:
            with self._procs_lock:
                self._procs.discard(proc)
                cancelled = proc in self._cancelled
                self._cancelled.discard(proc)
        if cancelled:
            raise InterpretError("cancelled")
        if proc.returncode != 0:
            detail = (stderr.strip() or stdout.strip() or f"exit code {proc.returncode}").splitlines()
            raise InterpretError(detail[-1] if detail else f"exit code {proc.returncode}")
        return stdout

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def cancel(self) -> None:
        """Stop every running gentle-shell call; each one raises InterpretError("cancelled")."""
        with self._procs_lock:
            procs = list(self._procs)
            self._cancelled.update(procs)
        for proc in procs:
            self._kill(proc)

    def command(self, prompt: str) -> list[str]:
        args = ["-p", "--mode", "json", *QUIET_FLAGS, "--thinking", "off"]
        if self.model:
            args += ["--model", self.model]
        return [*args, prompt]

    def interpret(self, mood: str, current: Style) -> Style:
        """Blocking: ask the model for the style of `mood`; fields it omits keep `current`."""
        return self.interpret_with_usage(mood, current)[0]

    def interpret_with_usage(self, mood: str, current: Style) -> tuple[Style, Usage | None]:
        """Like `interpret`, plus the tokens and cost of the call (None when Gentle Shell does not report them)."""
        cur = current.to_dict()
        cur.pop("mood", None)
        prompt = PROMPT.format(mood=mood, current=json.dumps(cur), keys=", ".join(KEYS), modes=", ".join(MODES),
                               chords=", ".join(CHORD_INSTRUMENTS), leads=", ".join(LEAD_INSTRUMENTS),
                               drums=", ".join(DRUMS), genre_names=", ".join(GENRE_NAMES), genres=genre_lines())
        text, usage = parse_output(self._run(self.command(prompt)))
        data = extract_json(text)
        data["mood"] = mood
        style = Style.from_dict(data, current)
        if not valid_groove(data.get("groove"), style.genre):   # a new mood never keeps the old rhythm by accident
            options = [g for g in groove_names(style.genre) if g != current.groove]
            style = replace(style, groove=random.choice(options) if options else "")
        return style, usage

    def compose(self, mood: str, current: Style, recent: Iterable[str] = ()) -> tuple[Style, Usage | None]:
        """Blocking: the style a listener's request asks for, and the usage of the call. New music carries a song of its
        own, far from `recent` (`Style.brief`s of the last pieces); an adjustment keeps the one `current` plays."""
        rng, recent = np.random.default_rng(), tuple(recent)
        playing = {k: v for k, v in current.to_dict().items() if k not in ("mood", "song", "name", "progression")}
        example = write_song(Style(mode=current.mode), rng).to_dict()
        example = {"form": example["form"][:3], "A": example["A"]}
        prompt = SONG_PROMPT.format(
            mood=mood, current=json.dumps(playing), genre=current.genre, keys=", ".join(KEYS), modes=", ".join(MODES),
            chords=", ".join(CHORD_INSTRUMENTS), leads=", ".join(LEAD_INSTRUMENTS), drums=", ".join(DRUMS),
            recent="\n".join(f"- {line}" for line in recent) or "- (none yet)", comps=", ".join(COMPS),
            spark=_spark(recent, rng),
            example=json.dumps(example), genre_names=", ".join(GENRE_NAMES), genres=genre_lines(songs=True))
        text, usage = parse_output(self._run(self.command(prompt)))
        data = extract_json(text)
        # an answer cut short leaves a part of its song as the only whole object
        if data.keys() & {"melody", "bass", "comp"} or not data.keys() & {"kind", "name", "song", *ADJUSTABLE}:
            raise InterpretError("the model answered with no JSON object")
        song = Song.from_dict(data.get("song"))
        kind = str(data.get("kind", "")).strip().lower()
        if kind == "adjust" or (kind != "new" and song is None and "name" not in data):
            return Style.from_dict({**{k: v for k, v in data.items() if k in ADJUSTABLE}, "mood": mood}, current), usage
        style = Style.from_dict({**data, "mood": mood, "groove": ""}, Style(genre=current.genre))   # its rhythm is the song's
        if song is None:                                     # it asked for new music and left the score out
            song = write_song(style, rng)
            style = replace(style, song=song, progression=song.parts[0].degrees[:8])
        return style, usage

    def list_models(self) -> list[str]:
        """`provider/model` ids Gentle Shell can use."""
        out = self._run(["--no-mcp", "--no-skill-registry", "--list-models"])
        models = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] != "provider":
                models.append(f"{parts[0]}/{parts[1]}")
        return models
