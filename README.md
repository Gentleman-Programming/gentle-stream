<!-- markdownlint-disable-next-line MD041 -->
<a id="top"></a>

<div align="center">

<h1>gentle-stream</h1>

<p><strong>Endless generative music in your terminal, steered by how you feel.</strong></p>

<p>
<img src="https://img.shields.io/badge/Python-3.13-F095C8?style=for-the-badge&labelColor=1A1218" alt="Python 3.13">
<img src="https://img.shields.io/badge/genres-20-F095C8?style=for-the-badge&labelColor=1A1218" alt="20 genres">
<img src="https://img.shields.io/badge/macOS%20%C2%B7%20Linux-D7A0B8?style=for-the-badge&labelColor=1A1218" alt="Platform: macOS · Linux">
<a href="LICENSE"><img src="https://img.shields.io/badge/MIT-D7A0B8?style=for-the-badge&labelColor=1A1218" alt="License: MIT"></a>
</p>

<p>
<a href="https://gentlemanprogramming.com/"><strong>Website</strong></a> &bull;
<a href="https://www.youtube.com/@GentlemanProgramming"><strong>YouTube</strong></a> &bull;
<a href="https://github.com/Gentleman-Programming/gentle-stream"><strong>GitHub</strong></a>
</p>

<br/>

<p>
Type <em>"rainy night in a small café"</em> and the music turns into it at the next bar, without stopping.
<a href="https://github.com/Gentleman-Programming/gentle-shell">Gentle Shell</a> reads your mood with the model you
pick, and gentle-stream composes and synthesizes the rest live, bar by bar.
<strong>It never ends, it never repeats exactly, and every note is newly composed.</strong>
</p>

<img width="100%" src="docs/assets/tui.svg" alt="The gentle-stream TUI playing a lo-fi piece called Café Rain for the mood 'rainy night in a small café': title, key, tempo and progression, a rose-coloured spectrum, playback state, the chosen model with the session's token usage, the mood input and the key bindings in the footer." />

</div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Features

---

### Moods, not settings — Say how it should feel

Describe a feeling, a concept, a place or a scene, in any language. Gentle Shell turns it into **a new song, written for that request** by the model you choose: its form, chords, melody, bass and drums, next to the key, tempo and sound. Ask for a change instead (*"slower"*, *"no drums"*, *"more piano"*) and the song that is playing changes and goes on. Either starts at the next bar while the music keeps playing. A request takes a few seconds; if it fails, the status line says so and the music is untouched.

---

### Another request, another song — Not the same one with other instruments

The model writes a compact score and the engine plays it: it keeps the melody on the chords, thins what is crowded, leaves room to breathe and varies the song every time it comes around, so it never ends. `n` gives another song of the same mood right away: the engine writes it, without a model call. See [Songs](#songs).

---

### Real composition — Not a loop

Before your first request, and wherever a score says nothing, a composer plans every piece with a **song form** (intro → A → B → A' → breakdown → B' → release, then the form loops with fresh variation), cadences that resolve, passing chords, an occasional key lift, a **motif** developed by repetition, sequence, inversion and augmentation, a counter-melody in contrary motion and a bass line that walks into the next chord. Press `n` and you get a new piece with the same mood: new key, progression and melody.

---

### Twenty genres — Lo-fi by default

Lo-fi, ambient, chiptune, synthwave, jazz, rock/metal, electro, electro house, cumbia, dubstep, orchestral, boom bap, bossa nova, tango, hip hop, trap, chill electronic, lo-fi trap, electro trap and reggaeton. The model picks the genre from your mood, or you name it (*"jazz for a rainy night"*). Each genre has its own voices, rhythmic treatment, drum patterns and master chain, and they all share the same composer. See [Genres](#genres).

---

### Procedural or sampled — Your choice, no setup required

Every instrument is synthesized out of the box. Run `gentle-stream setup-samples` once and the tonal voices and drums switch to the **FluidR3_GM** soundfont (MIT), rendered note by note with FluidSynth. If anything is missing, it falls back to the procedural instruments. See [Sampled instruments](#sampled-instruments).

---

### Seamless, real-time audio — No clicks, no gaps

The engine renders one bar at a time, with note tails ringing into the next bar, and runs the result through a stateful master chain (vinyl, room, convolution reverb, tape wow, tone, bus compressor, tape saturation), so bars join seamlessly. A producer thread stays about one second ahead; the audio callback only copies samples. Pause, volume and `n` all fade or crossfade.

---

### Saved prompts — Keep what you love

Press `s` to save what is playing under a name. gentle-stream stores the prompt **and the musical parameters it produced**, so pressing `p` later brings that sound back instantly, with no model call: the same song when it was written for a request, a newly generated piece otherwise.

---

### Saved pieces — The same notes again

`gentle-stream ctl save` keeps the very piece you are hearing: its style **and its seed**, so it plays the same notes again. Put pieces in playlists, or export one to a WAV file. See [Saved pieces and playlists](#saved-pieces-and-playlists).

---

### Token-aware — You see what each mood costs

Only describing a mood calls a model. The status line shows what that call used, and the model line keeps a running total for the session. Everything else costs zero tokens. See [Token usage](#token-usage).

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Get started

**Requirements**

| You need | Why |
| :--- | :--- |
| [uv](https://docs.astral.sh/uv/) | Installs and runs gentle-stream (Python 3.13) |
| [Gentle Shell](https://github.com/Gentleman-Programming/gentle-shell) | `gentle-shell` on your `PATH`, with at least one signed-in model provider; it interprets your moods |
| An audio output device | Playback goes through PortAudio (`sounddevice`); on Linux install your distro's PortAudio package (for example `libportaudio2`) |
| FluidSynth *(optional)* | Only for sampled instruments: `brew install fluid-synth` or your system's `fluidsynth` package |

**Install as a command**

```bash
uv tool install 'gentle-stream[samples] @ git+https://github.com/Gentleman-Programming/gentle-stream@v0.2.0'
gentle-stream
```

**Or run from a clone**

```bash
git clone https://github.com/Gentleman-Programming/gentle-stream
cd gentle-stream
uv run gentle-stream
```

It starts playing right away. Press `/`, describe a mood, press `Enter`.

```bash
gentle-stream --mood "rainy night in a small café"        # interpret a mood on start
gentle-stream --model claude-bridge/claude-haiku-5-5      # choose the model up front
gentle-stream setup-samples                               # optional: sampled instruments (~120 MB, once)
gentle-stream setup-samples --recorded                    # optional: recorded CC0 instruments too (~760 MB)
gentle-stream --help                                      # every flag and key
```

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## How it works

```mermaid
flowchart LR
    M["Your mood<br/><i>rainy night in a small café</i>"] --> GS["gentle-shell -p --mode json<br/>with the model you chose"]
    GS --> S["JSON style and song<br/>genre · key · mode · bpm · colour<br/>form · chords · melody · bass · drums"]
    S --> C["Arranger<br/>plays the song: harmony, voices,<br/>variation (or the shared composer)"]
    C --> G["Genre<br/>voices · rhythm · drums"]
    G --> I["Instruments<br/>procedural or FluidR3_GM"]
    I --> MC["Master chain<br/>reverb · compressor · tape"]
    MC --> A["Audio callback<br/>~1 s buffered ahead"]
```

| Stage | Module | What happens |
| :--- | :--- | :--- |
| **Mood** | `bridge.py` | Runs `gentle-shell -- -p --mode json --no-session -nt -ns -np -nc --no-mcp --no-themes --no-skill-registry --thinking off [--model …] "<prompt>"`, reads the answer and token usage from the final assistant `message_end` event, and extracts one JSON object |
| **Style** | `style.py` | Validates and clamps every field (`name`, `genre`, `key`, `mode`, `bpm`, `progression`, `chords`, `lead`, `drums`, `energy`, `brightness`, `swing`, `vinyl`, `space`, `lead_density`, `groove`, `song`); anything missing or invalid keeps the current value |
| **Song** | `song.py`, `songwriter.py` | The written score: reads the model's compact notation, drops what is broken, and stores it back as written. `songwriter.py` writes another one for `n` |
| **Composer** | `arranger.py`, `composer.py` | Plays the song (`arranger.py`) or, without one, writes the piece from the seed (`composer.py`). Decides **what** plays in each bar: section, energy, chord, key lift, active layers, and the notes of the lead, counter-melody and bass. Pure and deterministic per seed |
| **Genre** | `genres/` | Decides **how** it sounds: voices, chord rhythm (sustained, comped, arpeggiated, strummed…), drum patterns and master settings |
| **Instruments** | `genres/*.py`, `synth.py`, `samples.py` | Procedural oscillators, envelopes and filters, or FluidR3_GM notes rendered offline by FluidSynth and level-matched to the procedural voices |
| **Engine** | `engine.py`, `mastering.py` | Mixes each bar into a buffer whose tails ring into later bars, then applies the stateful master chain: vinyl, room, procedural-IR convolution reverb, tape wow, tone, RMS bus compressor, tape saturation |
| **Player** | `player.py` | A producer thread keeps about one second of audio queued; the audio callback only copies samples, applies a smoothed gain and feeds the spectrum. The screen shows the bar you are **hearing**, not the one being rendered |
| **TUI** | `app.py` | A Textual app in the gentlemanprogramming.com palette (a `gentleman` theme: rose and pink on deep plum) |

Model extensions stay enabled on purpose: some providers (such as `claude-bridge`) are extensions.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Controls

| Key | Action |
| :--- | :--- |
| `space` | Play / pause (smooth fade, no clicks) |
| `n` | Next song with the same mood: new key, form, chords, melody and rhythm, right away and without a model call |
| `/` | Describe a mood; `Enter` sends it, `Esc` leaves the input |
| `m` | Choose the model Gentle Shell uses (listed from `gentle-shell -- --list-models`); `Enter` picks, `Esc` keeps the current one |
| `o` | Choose the audio output device; the music moves to it without restarting (see [Output device](#output-device)) |
| `s` | Save what is playing under a name; `Enter` saves (an existing name is replaced), `Esc` cancels |
| `p` | Saved prompts: `Enter` applies one instantly, `d` or `Delete` removes it, `Esc` closes |
| `+` / `-` | Volume up / down by 5% |
| `↑` / `↓` | Volume up / down by 1% |
| `b` | Back: leave the app and keep the music playing in the background |
| `q` | Quit and stop the music (a running `gentle-shell` call is cancelled) |

### Flags

| Flag | Meaning |
| :--- | :--- |
| `--model provider/id` | Model Gentle Shell uses to interpret moods (default: Gentle Shell's default) |
| `--mood TEXT` | Mood to interpret as soon as the app starts |
| `--gentle-shell PATH` | `gentle-shell` executable to run (default: `gentle-shell`) |
| `--device NAME\|INDEX` | Audio output device to play on, remembered for next time (see [Output device](#output-device)) |
| `devices` | Subcommand: list the audio output devices |
| `setup-samples` | Subcommand: download the FluidR3_GM soundfont once; `--recorded` also downloads the recorded CC0 instruments (see below) |
| `ctl ACTION` | Subcommand: control the music playing in the background (see Background playback) |
| `moment KIND` | Subcommand: render an `epic` or `suspense` moment to a WAV file (see [Moments](#moments)) |

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Background playback

The music plays in a background player, one per user, that `gentle-stream` starts on its own. Press `b` to leave the app with the music still playing; run `gentle-stream` again and it attaches to the same music (with `--mood`, the new mood is sent to it). `q` stops the music and the player.

```bash
gentle-stream ctl status   # {"running": true, "playing": true, "name": "Midnight Rain", "genre": "lofi", "mood": ""}
gentle-stream ctl start    # start or attach to the music (may open the audio device, never calls a model)
gentle-stream ctl pause    # also: play, toggle, next
gentle-stream ctl stop     # ends the background player
gentle-stream ctl volume 60 --json
gentle-stream ctl mood "rainy night in a small café" --json
```

### Legacy text output (backward compatible)

| Command | Output | Exit code |
| :--- | :--- | :--- |
| `ctl status` | One JSON line; just `{"running": false}` when nothing plays | `0` |
| `ctl start` | One JSON line like `ctl status`; starts or attaches to the player | `0`, or `1` when it cannot start |
| `ctl play`, `pause`, `toggle`, `next`, `stop` | Nothing, or `gentle-stream: nothing is playing` on stderr | `0`, or `1` when nothing plays |

`ctl volume 60` and `ctl mood "text"` without `--json` also print nothing on success, and the usual `gentle-stream: …` error on stderr when they fail.

### Machine interface (`--json`)

Add `--json` to any `ctl` command and it prints one stable envelope per call on stdout — the interface Gentle Desktop consumes:

| Command | Meaning |
| :--- | :--- |
| `ctl status --json` | Current snapshot |
| `ctl start --json` | Start or attach to the player, then the snapshot |
| `ctl play` · `pause` · `toggle` · `next --json` | The action, then the resulting snapshot |
| `ctl volume N --json` | Set the volume to `N`, a whole percent `0`–`100` |
| `ctl mood "text" --json` | Turn `text` into a new song, or into a change of the one playing, and queue it |
| `ctl stop --json` | Stop the music and end the player |

**Success** prints one line whose shape is the snapshot plus `ok`:

```json
{"ok": true, "running": true, "playing": true, "volume": 60, "name": "Café Night", "genre": "jazz", "mood": "rainy night in a small café"}
```

Fields, in order: `ok` (always `true` on success), `running`, `playing`, `volume` (whole percent 0–100), then `name`/`genre`/`mood` when a player is running. `ctl status --json` with no player returns just `{"ok": true, "running": false}` (exit `0`). `ctl start --json` behaves like `ctl status --json` but starts or attaches first, so on success `running` is `true`. `ctl stop --json` returns `{"ok": true, "running": false}` when it stopped a player, and the `nothing_playing` failure below (exit `1`) when there was none. `name`/`genre`/`mood` report the current parameters — the style being rendered; for `mood` they are the style that was just queued, which becomes audible at the next bar. Every action response is the actual resulting snapshot, never an assumed success.

**Failure** exits non-zero and prints one safe envelope:

```json
{"ok": false, "error": {"code": "nothing_playing", "message": "nothing is playing"}}
```

The error codes are `nothing_playing`, `invalid_request` and `unavailable`, plus `not_found` and `exists` for the [library](#saved-pieces-and-playlists) and [groove](#grooves) commands; messages are fixed text with no keys, socket paths, tokens or tracebacks.

**Volume** is a whole percentage `0`–`100` (mapped to the player's 0.0–1.0 gain). Non-numeric, out-of-range or extra arguments are rejected as `invalid_request` before the player is ever contacted.

**Mood** takes the rest of the line as text (spaces and Unicode preserved); it must be non-empty and at most 200 characters. It is synchronous: `ctl mood` waits for Gentle Shell to interpret the text with the chosen model (one model call — the only thing that spends tokens — using the same interpretation as the TUI's mood prompt), then queues the resulting style at the next bar. The response reflects the queued style immediately, before it is audible. A failed interpretation returns `unavailable` and leaves the music untouched.

**Start** starts the background player when none is running, or attaches to the one already playing, through the same owner the TUI uses (`client.ensure`). It may open the audio device, but it makes **no model call** — mood interpretation stays a separate `ctl mood` call. If the player cannot be started (for example, the audio output cannot be opened), it exits `1` with the safe `unavailable` envelope. `start` is the only `ctl` action that spawns: `status`, `play`, `pause`, `toggle`, `next`, `stop`, `volume`, `grooves`, `groove` and the library commands never start a player.

The player listens on a Unix socket in a private directory (`$XDG_RUNTIME_DIR/gentle-stream`, default `~/.cache/gentle-stream/run`, mode `0700`), authenticated with a random key in a `0600` file. A player that crashed is detected and replaced on the next start. If the audio output cannot be opened, `gentle-stream` prints the error and exits with `1`.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Output device

The music plays on the system default output until you choose another one. The choice is remembered.

```bash
gentle-stream devices                 # list the outputs: * system default, > chosen output
gentle-stream --device "studio"       # play on it: an index, a full name, or part of exactly one name
```

```text
    1  MacBook Pro Speakers *
>   2  Studio Display Speakers
    3  BlackHole 2ch
* system default · > chosen output (remembered)
```

| | |
| :--- | :--- |
| **In the app** | `o` opens the device list; `Enter` switches, `Esc` cancels. The piece keeps playing on the new device |
| **Remembered in** | `~/.config/gentle-stream/audio.json` (or `$XDG_CONFIG_HOME/gentle-stream/audio.json`), by device name |
| **Device gone** | If the remembered device is not connected when the player starts, the music plays on the system default and the status line says so |
| **Errors** | An unknown or ambiguous `--device` exits with `1` before anything starts; a device that cannot be opened is reported and the music stays on the current one |

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Token usage

After each interpretation the status line shows what that call used, and the model line keeps the session total:

```text
Up next: Café Rain · lofi · F dorian · 74 bpm · 1-4-7-3 · rhodes/piano · drums lofi · 17.7k tokens · $0.0001
model: claude-bridge/claude-haiku-5-5 · session: 35.4k tokens · $0.0015
```

| Action | Calls a model? |
| :--- | :--- |
| Describing a mood (`/`, `--mood`, or `ctl mood`) | **Yes** — the only thing that does |
| Playback, `space`, `n`, volume, output device, `ctl status`/`start`/`play`/`pause`/`toggle`/`next`/`stop`/`volume` | No |
| Saving (`s`) or applying (`p`) a prompt | No |
| Saving, playing or exporting a piece, playlists, choosing a groove | No |
| Failed or cancelled requests | Add nothing to the total |

The cost is the one Gentle Shell reports, in US dollars. Providers used through a subscription (such as `claude-bridge`) report `$0.0000`. Opening the model picker runs `gentle-shell -- --list-models`, which lists models without calling one.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Saved prompts

| | |
| :--- | :--- |
| **Save** | `s`, type a name (up to 40 characters), `Enter` |
| **Apply** | `p`, pick one, `Enter` — starts at the next bar and sounds like it did when you saved it |
| **Delete** | `p`, highlight one, `d` or `Delete` |
| **File** | `~/.config/gentle-stream/presets.json` (or `$XDG_CONFIG_HOME/gentle-stream/presets.json`) |
| **Format** | Plain JSON with the prompt and its musical parameters, rewritten atomically |
| **Safety** | An unreadable file is reported and never overwritten; invalid entries are skipped; every value is validated like a model answer, so a hand-edited file still plays |

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Saved pieces and playlists

A saved prompt brings back the sound and the song, if it has one, with new variations; a saved **piece** plays the same notes again from start to end, because it also keeps the seed. Pieces are saved from the terminal or by an app, and can be grouped in playlists.

```bash
gentle-stream ctl save "Late café" --playlist "Night work"   # the piece you are hearing right now
gentle-stream ctl library                                    # saved pieces with their ids, and the playlists
gentle-stream ctl play-piece 1f6c1ca5313a
gentle-stream ctl play-playlist "Night work"
gentle-stream ctl export 1f6c1ca5313a -o late-cafe.wav       # without an id: the piece you are hearing
```

| Command | Meaning | `--json` answer |
| :--- | :--- | :--- |
| `ctl save [NAME] [--playlist NAME]` | Save the audible piece, named like it unless you say otherwise; `--playlist` also adds it there | `piece` and the library |
| `ctl library` | List the saved pieces and the playlists | the library |
| `ctl play-piece ID` | Play a saved piece right away, with the same notes; the pieces after it are new, with its mood | snapshot |
| `ctl play-playlist NAME` | Play each piece whole (its song form once), in order, and around again; `next` moves to its next piece, and a mood, a prompt or another piece leaves it | snapshot |
| `ctl rename ID NAME` | Rename a saved piece | the library |
| `ctl delete ID` | Delete a saved piece, also from every playlist | the library |
| `ctl playlist-add ID NAME` | Add a piece at the end of a playlist, creating it; a piece already there stays where it is | the library |
| `ctl playlist-remove ID NAME` | Take a piece out of a playlist; it stays saved | the library |
| `ctl playlist-delete NAME` | Delete a playlist; its pieces stay saved | the library |
| `ctl export [ID] [-o FILE] [--force]` | Write a saved piece, or the audible one, to a 16-bit stereo WAV (default `<name>-<seed>.wav` here) | `file`, `name`, `seconds` |

The snapshot is the one of [`ctl status --json`](#machine-interface---json). The library is the result after the change:

```json
{"ok": true, "pieces": [{"id": "1f6c1ca5313a", "name": "Late café", "mood": "rainy night", "style": {"name": "Late café", "genre": "lofi", "…": "…"}, "seed": 484419259, "engine": "0.2.0", "saved_at": "2026-12-29T18:28:30+00:00"}], "playlists": [{"name": "Night work", "pieces": ["1f6c1ca5313a"]}]}
```

- **Player:** only `save`, `play-piece`, `play-playlist` and an export without an id need the music on (`nothing_playing` otherwise), and none of them starts it. A playlist that is playing keeps the pieces it had when it started.
- **Export:** renders offline from the style and the seed, without the audio device or the player: the song's own form once and its tail. The file appears whole or not at all, and an existing one is refused (`exists`) unless you add `--force`.
- **Same notes:** the notes of a style and a seed belong to one version of gentle-stream, so each piece records its `engine`. A piece may sound different after installing or removing the sampled instruments.
- **File:** `~/.config/gentle-stream/library.json` (or `$XDG_CONFIG_HOME/gentle-stream/library.json`), mode `0600`, rewritten atomically under a lock, so several processes never lose each other's changes. A damaged file is reported and never overwritten, and unknown fields are kept. `presets.json` is a separate file and is not touched.

Over the player's socket, the `state` answers the same about the audible piece in `now`: `style`, `seed`, `engine` and `playlist` (the playlist's name, or `null`), next to its `groove` and the `grooves` to choose from. A `style` carries its score in `song`, or `null`; the `state` also answers `recent`, the last four pieces in a line each. `set_style` with the `song` that is playing adjusts it from the same bar; any other style starts a piece.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Genres

The genre is part of the style: it shows on the details line, survives `n` and is kept by saved prompts (prompts saved before genres existed load as lo-fi). A request that only adjusts the music keeps the current genre.

| Genre | Sound | Typical tempo | With samples |
| :--- | :--- | :--- | :--- |
| `lofi` *(default)* | Felt piano, rhodes, nylon guitar or warm pad, sub bass, dusty swung drums, vinyl crackle, small room, tape wow | 60–92 bpm | FluidR3_GM piano, rhodes, nylon, pad and drums; the sub stays synthesized |
| `ambient` | Slow swelling additive pads, a high FM celesta, sustained sub, starlight air; no drums, a lot of space, clean wide master | 50–80 bpm | Warm Pad, Space Voice, Celesta, Orchestral Harp, piano; sub and air stay synthesized |
| `chiptune` | Four 8-bit channels: pulse lead, fast pulse arpeggios, stepped triangle bass, noise drums; dry and bright | 100–140 bpm | Always procedural (samples do not fit 8-bit) |
| `synthwave` | Detuned saw pads with opening filters, saw/square lead with echo, 16th arpeggiator, pulsing octave bass, gated-reverb snare | 80–118 bpm | Saw Lead, Polysynth, Synth Bass and the Electronic kit, with the gated tail layered on |
| `jazz` | Extended chords, rootless swung comping, walking upright bass, brushes and a spang-a-lang ride, strong swing | 60–140 bpm | Acoustic bass, piano, rhodes, jazz guitar, vibraphone, tenor sax, Jazz and Brush kits |
| `rock` | Double-tracked palm-muted power chords, picked bass, lead guitar, driving drums, crash on every section | 90–140 bpm | Distortion, Overdriven and Clean Guitar, Picked Bass, Strings and the Power kit |
| `electro` | Classic electro-funk: syncopated 808 breakbeats (never four-on-the-floor), funky 16th synth bass, robotic square riffs and arpeggios, cowbell; tight and dry | 100–130 bpm | The real TR-808 kit, Saw/Square Lead, Synth Bass, Synth Strings |
| `electrohouse` | Four-on-the-floor kick, clap on 2 and 4, off-beat open hats, dirty distorted bass riffs, sidechain-pumped supersaws, risers and snare rolls into drops | 124–132 bpm | Electronic kit, Saw Lead, Polysynth; the dirty bass stays synthesized |
| `cumbia` | Guacharaca "ch-chik", tambora and congas, root-fifth bass with pickups, off-beat keyboards, accordion lead (digital-cumbia synth when bright) | 85–110 bpm | Guiro, congas, maracas, cabasa, timbales, Finger Bass, Accordion, Tango Accordion, Drawbar Organ |
| `dubstep` | 140 bpm half-time drums, deep sine sub, LFO wobble bass synced to 1/4–1/16 and triplets, growls, risers and drops | 136–140 bpm | Power and Standard kit drums; sub, wobble, growl and risers stay synthesized |
| `orchestral` | Cinematic, epic trailer sound: spiccato string ostinatos, sustained strings, trombones and tuba on the roots, a heroic horn melody (trumpet, violins or choir), timpani on downbeats and rolls with a cymbal swell into every section, big drums; the breakdown thins to a few strings, B' is the full tutti; plain triads, large clean hall | 66–132 bpm | Strings, Slow Strings, Violin, Viola, Cello, French Horn, Trumpet, Trombone, Tuba, Brass Section, Harp, Timpani, Choir Aahs, Orchestra kit; the cymbal swell stays synthesized |
| `boombap` | 90s boom bap: hard dusty kick, cracking snare on 2 and 4, swung 16ths, chopped piano/rhodes/vibes stabs, upright or finger bass, sparse hook, vinyl and tape | 84–96 bpm | Piano, rhodes, vibraphone, jazz guitar, acoustic and finger bass, Room kit kick, Standard kit snare, side stick and hats |
| `bossanova` | Nylon guitar batida felt in two, maj7/ninth harmony with chromatic approach chords, upright bass, cross-stick clave and shaker, soft flute, vibraphone or sax melody | 120–140 bpm | Nylon guitar, piano, rhodes, strings, flute, vibraphone, tenor sax, acoustic bass, side stick, maracas and the Jazz kit kick; the brush swirl stays synthesized |
| `tango` | Argentine tango: marcato in 4 and the 3-3-2 sincopa on piano, double bass and strings, string arrastres and chops instead of drums, bandoneon and violin melodies, minor-key drama with swells; warm room | 60–70 bpm (half notes, a quarter of about 120–140) | Piano, Tango Accordion (bandoneon), nylon guitar, acoustic bass, violin, strings; the chop stays synthesized |
| `hiphop` | Modern, clean rap beat: 808 kit with the snare on 2 and 4, long warm keys, round sub bass; no dust or chopped samples (that is `boombap`) | 78–100 bpm | Piano, rhodes, nylon, pad and the TR-808 kit; the sub stays synthesized |
| `trap` | Half-time snare, fast hi-hat rolls, deep tuned 808 bass under dark keys | 110–140 bpm | Piano, rhodes, nylon, pad and the TR-808 kit; the 808 bass stays synthesized |
| `chill_electronic` | Soft electronic music: a gentle four-on-the-floor pulse, mellow synth chords, airy melodies, sub bass; clean, no crackle | 80–110 bpm | Square Lead, E. Piano, Charang, Synth Strings, Saw Lead and the TR-808 kit; the sub stays synthesized |
| `lofi_trap` | Trap drums and 808 bass under warm, dusty lo-fi keys on tape | 90–120 bpm | As `trap` |
| `electro_trap` | Trap drums and 808 bass under robotic synth stabs and leads | 110–140 bpm | Square and Saw Lead, E. Piano, Charang, Synth Strings and the TR-808 kit; the 808 bass stays synthesized |
| `reggaeton` | Syncopated dembow kick with clap and snare on 2 and 4, off-beat guitar or key chops, round syncopated bass | 85–110 bpm | Nylon guitar, E. Piano, Square and Saw Lead, Synth Strings, Synth Bass and the TR-808 kit |

`rock` covers metal too: with busy drums at energy 0.7 or more it switches to 16th-note chugs and gallops, double kick and china accents.

The four shared tone colours (`piano`, `rhodes`, `nylon`, `pad`) mean something different in each genre (in chiptune they are pulse widths, in rock they are guitars), so the model's answer schema and saved prompts stay the same everywhere.

### Songs

A request for new music comes back as a song. The model is told the key, tempo, form, chords and first notes of the last four pieces, as what to avoid, and gets a different starting point each time. The score travels in the style as `song`, so a saved prompt or piece brings it back:

```json
{"form": ["ventana A 6 .2 cl", "taza B 8 .42 cbdl"],
 "A": {"chords": "2-7:4 5-7:2 7:2 1-9:4", "melody": "r:.5 1:.5 2:.5 1:.5 -1:1.5 1:.5 2:1.5 1:.5 0:1 r:1", "register": "mid",
       "bass": "1:2.5 5:.5 1:1", "comp": "down x.....x...x.....", "kick": "X.........x.....", "rim": "........x......."},
 "B": {"chords": "6-7:6 3-add9:2 4-9:4", "melody": "5:1.5 6:.5 5:1 3:1 7:2 r:2", "comp": "broken", "groove": "bossa"}}
```

| Field | Meaning |
| :--- | :--- |
| `form` | Up to 12 sections, 8 to 96 bars in all: name, part, bars, energy, and what plays (`c` chords, `b` bass, `d` drums, `l` lead) |
| `chords` | `degree-colour/bass:beats`: colour `7`, `9`, `add9`, `sus`, `dom` or none; `/3` puts the third in the bass. Chords change on beats 1 and 3 and last from half a bar to several |
| `melody` | `step:beats`, `r` rests. Step 1 is the tonic, 8 the one above, 0 the note below 1. One phrase, up to 8 bars; `register` is `low`, `mid` or `high` |
| `bass` | One or two bars of chord tones (`1`, `3`, `5`, `7`, `8`), `a` for an approach to the next chord |
| `comp` | `block`, `strum`, `up`, `down`, `broken`, `stabs` or `pad`, and optionally where, on a step grid |
| Drums | `kick`, `snare`, `rim`, `hat`, `shaker`, `conga` as 8, 16 or 32 steps (12 or 24 for triplets): `X` accent, `x` hit, `o` ghost; or a `groove` |

- **What is missing or broken** is left out and played as before songs existed: the shared composer's melody, the genre's own chords, bass or drums. If a model asks for new music and writes no usable score, the engine writes the song.
- **Adjustments** keep the score, the seed and the bar: *"slower"* changes the tempo of the song you are hearing.
- **Over and over:** the first time through is the score; later ones vary it with ornaments, an octave, a layer that drops out or a counter-melody.
- **`n`** writes another song in the engine: another key, tempo, form, chord lines, motif, bass and rhythm, with the same mood, mode and energy. It is instant and free; a model would take several seconds.
- **Only 4/4.** The engine, the genres' patterns and the chord grid count four beats per bar. A triplet grid gives a 6/8 feel.

| Genre | What it plays of a song |
| :--- | :--- |
| `lofi`, `jazz`, `bossanova` | Everything. In jazz it swings; without `bass`, `comp` or drums in the score, jazz walks and comps, and bossa nova plays its batida and clave |
| `ambient` | Melody, harmony, form, comp over the pads, and a sustained bass on the chord roots; no drums |
| The other sixteen | Form, energy, harmony and melody, with their own chord rhythm, bass and drums |

### Grooves

A groove is a named rhythmic base: where the kick, the snare, the hats, the bass and the chords fall, and how they swing. Another groove makes the same piece feel like another song. Lo-fi has eight; the other genres keep their own patterns for now.

| `lofi` groove | Feel |
| :--- | :--- |
| `boom-bap` | Classic head-nod: snare on 2 and 4, syncopated kick with the bass locked to it, chord stabs |
| `half-time` | Slow and heavy: one snare per bar, on beat 3, quarter-note hats, long bass, held chords |
| `laid-back` | Drunken and lazy: the snare drags behind the beat, the kick tumbles on late 16ths |
| `six-eight` | A brushed waltz sway: triplet hats, bass on one, chords answering |
| `bossa` | Rim clave instead of a snare, heartbeat kick, running shaker, syncopated chords |
| `four-floor` | Soft house pulse: kick on every beat, off-beat hats, bouncing bass |
| `broken-beat` | Kick and snare trade dotted 8ths; the backbeat lands on the and of 2 and on 4 |
| `drumless` | No kick or snare: a hand drum and a shaker around long chords |

A [song](#songs) brings its own rhythm, which may be one of these; choosing a groove by hand plays the song on it. Saved prompts and pieces keep theirs. A style saved without a groove sounds exactly as it did. To change only the rhythm, choose one yourself: the piece goes on with its genre, key, tempo, chords and instruments, and the new groove starts at the next bar.

```bash
gentle-stream ctl grooves            # the ones of the current genre; > marks the one playing
gentle-stream ctl groove half-time
```

With `--json` both answer the genre, the groove (`null` for the genre's own patterns; after `ctl groove`, the one just queued) and the choices (empty in a genre without grooves):

```json
{"ok": true, "genre": "lofi", "groove": "half-time", "grooves": [{"name": "boom-bap", "description": "classic head-nod: …"}, {"name": "half-time", "description": "slow and heavy: …"}]}
```

**Adding grooves to a genre** means filling its `grooves` with `Groove` patterns ([`base.py`](src/gentle_stream/genres/base.py)) and playing them in its `schedule`, as [`lofi.py`](src/gentle_stream/genres/lofi.py) does; the prompt, `ctl` and the `state` pick them up.

**Adding a genre** touches one module in [`src/gentle_stream/genres/`](src/gentle_stream/genres/); [`base.py`](src/gentle_stream/genres/base.py) documents the interface, and [`tests/test_genres_contract.py`](tests/test_genres_contract.py) checks every registered genre on both backends.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Moments

A moment is music for one occasion: a finite piece with an arc and an exact duration, rendered offline to a WAV file (no background player, no audio device). It works with every genre and both backends.

```bash
gentle-stream moment epic                                    # 30 s, orchestral, writes epic-<seed>.wav
gentle-stream moment epic --duration 15 --genre synthwave -o launch.wav
gentle-stream moment suspense --duration 20 --seed 7
gentle-stream moment suspense --mood "a door creaks open in an empty house"
```

| Kind | Arc |
| :--- | :--- |
| `epic` | Announcement / trailer music: a build whose energy rises into a timpani and snare roll (a riser in other genres), the hit on a downbeat at about two thirds of the duration (tutti plus an impact), the climax, then a final stinger chord that rings out |
| `suspense` | A reveal: sustained tension (tonic pedal, ostinato, suspensions and an unresolved diminished chord), a short near-silence, then the reveal (a bright tonic with a major third plus an impact) and its decay |

| Option | Meaning |
| :--- | :--- |
| `--duration SECONDS` | 5–300, default 30. The file is exactly that long: the tempo is chosen inside the genre's range so the hit lands on a downbeat, and the last chord rings and fades to silence inside the duration |
| `--genre NAME` | Any genre of the stream (default `orchestral`) |
| `--mood TEXT` | Interpreted by Gentle Shell exactly like in the app (`--model` and `--gentle-shell` go before `moment`); `--genre` still wins. Without it the kind's own style is used: epic is minor, ~120 bpm and bright; suspense is minor, slow and dark |
| `--seed N` | The same seed renders the same piece (default: random, printed) |
| `-o FILE` | Output path (default `<kind>-<seed>.wav` in the current directory) |

The WAV is 16-bit stereo at 44.1 kHz, peak-normalised to -1 dBFS. With the sampled instruments installed (`setup-samples`) they are used, otherwise the procedural voices. A moment is a finite form for the same composer and genres as the stream: each genre may override the `roll`, `impact` and `stinger` hooks of [`base.py`](src/gentle_stream/genres/base.py) (orchestral does), and the defaults work for all of them.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Sampled instruments

Optional. Without them every instrument is synthesized and nothing is ever downloaded.

```bash
brew install fluid-synth            # or your system's fluidsynth package
gentle-stream setup-samples         # downloads ~120 MB once; running it again does nothing
gentle-stream setup-samples --recorded   # optional: also the recorded instruments (~760 MB)
```

| | |
| :--- | :--- |
| **What** | The FluidR3_GM General MIDI soundfont, rendered note by note with FluidSynth through `pyfluidsynth` |
| **Source** | Debian's `fluid-soundfont-gm` package: `https://deb.debian.org/debian/pool/main/f/fluid-soundfont/fluid-soundfont-gm_3.1-5.3_all.deb` |
| **Integrity** | Checked against a pinned SHA-256 before extraction; on any failure nothing is left behind |
| **Location** | `~/.cache/gentle-stream/FluidR3_GM.sf2` (or `$XDG_CACHE_HOME/gentle-stream/`), with a `LICENSES.txt` next to it recording source, checksum and license |
| **License** | MIT — Copyright © 2000-2002, 2008 Frank Wen; © 2008 Toby Smithe. Music made with it can be used commercially; keep the MIT notice from `LICENSES.txt` |
| **Binding** | `pyfluidsynth`, the `samples` extra: included by `uv run` in a clone, and by the `[samples]` install above; add it to a clone with `uv sync --extra samples` |
| **Fallback** | If the soundfont, FluidSynth or the binding is missing, the procedural instruments play. The genre's master chain applies to both |

**License policy.** Only assets whose license is verified at the original source, and that allow commercial use of the resulting music, are accepted. The soundfont is never committed to or shipped with this repository. **GeneralUser GS was rejected**: it allows commercial music, but its author states they cannot be 100% sure where all of the samples originated. The reverb uses an impulse response generated by gentle-stream's own code, not a recording.

### Recorded instruments

Optional: `gentle-stream setup-samples --recorded` also downloads a library of real recorded instruments (about 760 MB download, 460 MB installed under `~/.cache/gentle-stream/recorded/`). Where a recording exists it plays instead of FluidR3_GM; anything else falls back to FluidR3_GM, then to the procedural voices. Without the library (plain `setup-samples`) the soundfont sounds exactly as before; to go back after installing it, move `~/.cache/gentle-stream/recorded/` away. The recordings play over FluidSynth, so they need the soundfont and the binding too.

- **Recorded:** grand piano, drawbar/percussive/rock/church organ, accordion, vibraphone, nylon, jazz, clean and distorted guitar, finger/pick/upright bass, violin, viola, cello, contrabass, string section, harp, timpani, trumpet, trombone, tuba, French horn, brass section, tenor sax; snare, side stick, hi-hats, toms, crash, cowbell, orchestral bass drum/snare/clash cymbals, congas, maracas, cabasa, guiro. Several takes per sound, picked deterministically per seed; held organ, string and wind notes loop their sustain.
- **Stays on FluidR3_GM:** rhodes, celesta, choir, alto sax, timbales, taiko, synths and 808, and the drum-kit kick and ride: no recording with a verified CC0 license was found for them.
- **Sources (all CC0 1.0, pinned to a commit, release or archive SHA-256):** Versilian Community Sample Library (VCSL), Versilian Studios Chamber Orchestra 2 Community Edition, and FreePats (electric bass YR, electric guitar FSBS clean/jazz/dist2, Spanish classical guitar, button accordion HN, world percussion, timpani, drawbar, percussive and rock organ emulations). Rejected: FreePats MuldjordKit (CC BY 4.0) and ColomboADK (GPL-2).
- Every file is verified against its SHA-256. Provenance and license per file are written to `~/.cache/gentle-stream/recorded/SOURCES.txt`. Nothing is redistributed with gentle-stream. `tools/build_recorded_manifest.py` regenerates the manifest (`src/gentle_stream/recorded.json`) from the pinned sources.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Originality

All music is generated: every melody, bass line and progression is written for the piece, by the model you chose or by the engine. The model is told to **never reproduce existing melodies, songs, riffs or soundtracks**, even when your mood names one; it only captures the general feel (genre, tempo, colour, energy). When the model writes the song, its melody is asked for from scratch, read as a bounded score in scale steps (never audio or a file), and adapted to the harmony by the engine. No check can prove a melody resembles nothing that exists.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Project layout

| Path | What it holds |
| :--- | :--- |
| [`src/gentle_stream/__init__.py`](src/gentle_stream/__init__.py) | CLI: flags, `setup-samples`, `devices`, `ctl`, `moment`, attaching to or starting the background player |
| [`src/gentle_stream/daemon.py`](src/gentle_stream/daemon.py) | The background player process: audio output, private socket, single instance |
| [`src/gentle_stream/client.py`](src/gentle_stream/client.py) | Attach to, start and control the background player (same interface as the in-process player) |
| [`src/gentle_stream/app.py`](src/gentle_stream/app.py) | Textual TUI, theme, spectrum, model picker, save and saved-prompt dialogs |
| [`src/gentle_stream/bridge.py`](src/gentle_stream/bridge.py) | Gentle Shell call, prompt, JSON and token-usage parsing, cancellation |
| [`src/gentle_stream/style.py`](src/gentle_stream/style.py) | The musical parameters and their validation; `n` variations |
| [`src/gentle_stream/song.py`](src/gentle_stream/song.py) | The written score and its notation |
| [`src/gentle_stream/songwriter.py`](src/gentle_stream/songwriter.py) | Writes another song of the same mood (`n`) |
| [`src/gentle_stream/arranger.py`](src/gentle_stream/arranger.py) | Plays a written song: fits it to the harmony, varies it |
| [`src/gentle_stream/composer.py`](src/gentle_stream/composer.py) | Song form, harmony, motif development, counter-melody, bass |
| [`src/gentle_stream/engine.py`](src/gentle_stream/engine.py) | Bar-by-bar rendering and the master chain |
| [`src/gentle_stream/moments.py`](src/gentle_stream/moments.py) | Moments: the arc of each kind, tempo fitting, offline rendering and WAV export |
| [`src/gentle_stream/mastering.py`](src/gentle_stream/mastering.py) | Procedural impulse response, convolution reverb, bus compressor, soft clip |
| [`src/gentle_stream/player.py`](src/gentle_stream/player.py) | Real-time playback, buffering, crossfades, spectrum |
| [`src/gentle_stream/samples.py`](src/gentle_stream/samples.py) | Soundfont download and verification, FluidSynth rendering |
| [`src/gentle_stream/synth.py`](src/gentle_stream/synth.py) | Shared oscillators, envelopes, filters, waveshaper |
| [`src/gentle_stream/presets.py`](src/gentle_stream/presets.py) | Saved prompts storage |
| [`src/gentle_stream/library.py`](src/gentle_stream/library.py) | Saved pieces and playlists storage |
| [`src/gentle_stream/export.py`](src/gentle_stream/export.py) | Offline rendering of a whole piece to WAV |
| [`src/gentle_stream/audio_devices.py`](src/gentle_stream/audio_devices.py) | Output device listing, `--device` matching and the remembered choice |
| [`src/gentle_stream/genres/`](src/gentle_stream/genres/) | One module per genre plus the registry |
| [`tests/`](tests/) | pytest suite, including TUI tests driven through Textual's test pilot with a fake audio stream |
| [`odd/tasks/`](odd/tasks/) | Feature documents: specs, tasks and evidence for every change |

## Tests

```bash
uv run pytest
```

The suite needs no audio device and no Gentle Shell: the player and the TUI are tested with a fake output stream and a fake shell. When the soundfont is installed, the player and app tests run on the sampled backend.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## Contributing

gentle-stream is built with [Gentle-AI](https://github.com/Gentleman-Programming/gentle-ai) and its **Organic Driven Development (ODD)** workflow:

1. **Open an issue first** describing the behavior you want.
2. **Substantial work gets a feature document** in [`odd/tasks/`](odd/tasks/) with the request, specs, tasks and evidence (see the existing ones for the shape).
3. **Test first**: add a failing behavior test, make it pass, then refactor while `uv run pytest` stays green.
4. **Keep it original and licensed**: no melodies of existing works, and only assets with a verified free license.

<div align="right"><a href="#top">Back to top</a></div>

<div align="center"><img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="28" alt="" /></div>

## About the author

Built by [Alan Buscaglia](https://github.com/Gentleman-Programming) (Gentleman Programming). The lo-fi sound started as the procedural bed behind the Gentleman Programming YouTube videos; gentle-stream renders it live and lets you steer it.

<div align="center">

<a href="https://gentlemanprogramming.com/"><img src="https://img.shields.io/badge/Website-F095C8?style=for-the-badge&labelColor=1A1218&logo=googlechrome&logoColor=F095C8" alt="Website"></a>
<a href="https://www.youtube.com/@GentlemanProgramming"><img src="https://img.shields.io/badge/YouTube-F095C8?style=for-the-badge&labelColor=1A1218&logo=youtube&logoColor=F095C8" alt="YouTube"></a>
<a href="https://github.com/Gentleman-Programming"><img src="https://img.shields.io/badge/GitHub-D7A0B8?style=for-the-badge&labelColor=1A1218&logo=github&logoColor=D7A0B8" alt="GitHub"></a>

</div>

---

<div align="center">

<img src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/rose.png" width="56" alt="" />

<br/>

<h3>gentle-stream is crafted with Gentle-AI</h3>

<a href="https://github.com/Gentleman-Programming/gentle-ai">
  <img width="220" src="https://raw.githubusercontent.com/Gentleman-Programming/gentle-ai/main/docs/assets/brand/built-with-gentle-ai.png" alt="Built with Gentle-AI" />
</a>

<br/><br/>

<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F095C8?style=for-the-badge&labelColor=1A1218" alt="License: MIT"></a>

</div>
