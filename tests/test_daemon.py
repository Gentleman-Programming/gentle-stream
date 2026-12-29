"""The background player: a `gentle-stream daemon` process that owns the audio, controlled over a private socket.

Every test runs its daemons in a short private runtime dir under /tmp (AF_UNIX paths are limited to ~104 bytes) with
a fake audio stream, and stops or kills them afterwards. The user's real runtime dir is never touched.
"""
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from gentle_stream import main
from gentle_stream.style import Style

REPO = str(Path(__file__).resolve().parents[1])


FAKE_DEVICES = [
    {"index": 0, "name": "MacBook Pro Microphone", "max_input_channels": 1, "max_output_channels": 0},
    {"index": 1, "name": "MacBook Pro Speakers", "max_input_channels": 0, "max_output_channels": 2},
    {"index": 2, "name": "Studio Display Speakers", "max_input_channels": 0, "max_output_channels": 2},
    {"index": 3, "name": "BlackHole 2ch", "max_input_channels": 2, "max_output_channels": 2},
]
BROKEN_DEVICE = 3   # FakeAudio refuses to open it, like a device that is busy or was just unplugged


def fake_devices(device=None, kind=None):
    """sounddevice.query_devices stand-in: two speakers, a loopback device and a microphone (input only)."""
    if kind == "output":
        return FAKE_DEVICES[1]
    return FAKE_DEVICES


def no_devices(device=None, kind=None):
    raise OSError("PortAudio library not found")


class FakeAudio:
    """sounddevice.OutputStream stand-in for the daemon process: a thread pulls the callback 4x faster than real
    time, so "now playing" advances like on a real device, only quicker. Every stream it opens is logged (its
    device, one line each) to $GENTLE_STREAM_FAKE_AUDIO_LOG."""

    SPEED = 4

    def __init__(self, callback, samplerate, blocksize, device=None, **kw):
        if device == BROKEN_DEVICE:
            import sounddevice as sd

            raise sd.PortAudioError("Device unavailable")
        if log := os.environ.get("GENTLE_STREAM_FAKE_AUDIO_LOG"):
            with open(log, "a") as f:
                f.write(f"{device}\n")
        self.callback, self.sr, self.blocksize = callback, samplerate, blocksize
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        out = np.zeros((self.blocksize, 2), dtype=np.float32)
        while not self._stop.wait(self.blocksize / self.sr / self.SPEED):
            self.callback(out, self.blocksize, None, None)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def close(self):
        if self._thread.is_alive():
            self._thread.join(timeout=2)


def no_device(**kw):
    import sounddevice as sd

    raise sd.PortAudioError("Error querying device -1")


def wait_for(cond, timeout=10.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 > timeout:
            raise AssertionError("condition not reached")
        time.sleep(0.02)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def daemon_pids(run):
    lock = run / "player.lock"
    text = lock.read_text().strip() if lock.exists() else ""
    return [int(text)] if text.isdigit() else []


@pytest.fixture
def runtime(monkeypatch):
    """A private runtime dir for the daemons of one test; any daemon left behind is stopped, then killed."""
    root = Path(tempfile.mkdtemp(prefix="gs-", dir="/tmp"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(root))
    monkeypatch.setenv("XDG_CACHE_HOME", str(root / "cache"))     # no soundfont: fast procedural instruments
    monkeypatch.setenv("PYTHONPATH", REPO)                          # the daemon imports FakeAudio from here
    monkeypatch.setenv("GENTLE_STREAM_AUDIO_FACTORY", "tests.test_daemon:FakeAudio")
    monkeypatch.setenv("GENTLE_STREAM_DEVICE_QUERY", "tests.test_daemon:fake_devices")
    monkeypatch.setenv("GENTLE_STREAM_FAKE_AUDIO_LOG", str(root / "audio.log"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root / "config"))     # the remembered device stays in here
    run = root / "gentle-stream"
    try:
        yield run
    finally:
        from gentle_stream import client

        pids = daemon_pids(run)
        try:
            client.connect().close()
        except (client.NoPlayer, client.PlayerError):
            pass
        finally:
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:   # it stopped on its own
                    pass
            shutil.rmtree(root, ignore_errors=True)


def run_ctl(capsys, action):
    code = main(["ctl", action])
    out, err = capsys.readouterr()
    return code, out, err


def run_ctl_json(capsys, argv):
    """Run `gentle-stream ctl <argv> --json` and return (exit code, stdout, stderr)."""
    code = main(["ctl", *argv, "--json"])
    out, err = capsys.readouterr()
    return code, out, err


# ------------------------------------------------------------ lifecycle
def test_the_first_client_starts_the_player_and_the_next_one_attaches(runtime):
    from gentle_stream import client

    first = client.ensure()
    pid = first.pid
    assert alive(pid) and pid != os.getpid()
    second = client.ensure()                       # a second TUI attaches to the same music
    assert second.pid == pid
    second.set_volume(0.3)
    first.spectrum(16)                             # polling refreshes the cached state
    assert first.volume == pytest.approx(0.3)
    second.detach()
    first.detach()
    assert client.connect().pid == pid             # detaching leaves it running


def test_the_runtime_dir_and_the_authkey_are_private(runtime):
    from gentle_stream import client

    client.ensure().detach()
    assert stat.S_IMODE(runtime.stat().st_mode) == 0o700
    assert stat.S_IMODE((runtime / "authkey").stat().st_mode) == 0o600
    assert stat.S_ISSOCK((runtime / "player.sock").stat().st_mode)


def test_a_wrong_authkey_is_refused(runtime):
    from multiprocessing.connection import AuthenticationError, Client

    from gentle_stream import client

    client.ensure().detach()
    with pytest.raises((AuthenticationError, EOFError, OSError)):
        Client(str(runtime / "player.sock"), family="AF_UNIX", authkey=b"not the key")
    assert client.connect().playing                # the player survives the attempt


def test_only_one_player_runs_per_user(runtime):
    from gentle_stream import client

    pid = client.ensure().pid
    second = subprocess.run([sys.executable, "-m", "gentle_stream", "daemon"], timeout=30,
                            capture_output=True, text=True)
    assert second.returncode == 0
    assert client.connect().pid == pid             # the running player kept its socket


def test_a_crashed_player_is_detected_and_replaced(runtime, capsys):
    from gentle_stream import client

    pid = client.ensure().pid
    os.kill(pid, signal.SIGKILL)                   # leaves the socket file behind
    wait_for(lambda: not alive(pid))
    assert (runtime / "player.sock").exists()
    assert run_ctl(capsys, "status") == (0, '{"running": false}\n', "")
    fresh = client.ensure()
    assert fresh.pid != pid and fresh.playing


def test_a_stale_socket_file_is_replaced(runtime):
    from gentle_stream import client

    runtime.mkdir(mode=0o700, parents=True)
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(runtime / "player.sock"))           # bound and closed: nobody listens
    s.close()
    with pytest.raises(client.NoPlayer):
        client.connect()
    assert client.ensure().playing


def test_stop_ends_the_player_process(runtime):
    from gentle_stream import client

    player = client.ensure()
    pid = player.pid
    player.close()                                 # what `q` does
    wait_for(lambda: not alive(pid))
    assert not (runtime / "player.sock").exists()
    with pytest.raises(client.NoPlayer):
        client.connect()


def test_sigterm_ends_the_player_cleanly(runtime):
    from gentle_stream import client

    pid = client.ensure().pid
    os.kill(pid, signal.SIGTERM)
    wait_for(lambda: not alive(pid))
    assert not (runtime / "player.sock").exists()


def test_an_audio_device_error_is_reported_to_the_client_and_no_player_stays(runtime, monkeypatch):
    from gentle_stream import client

    monkeypatch.setenv("GENTLE_STREAM_AUDIO_FACTORY", "tests.test_daemon:no_device")
    with pytest.raises(client.AudioError) as error:
        client.ensure()
    assert str(error.value) == "Error querying device -1"
    assert not (runtime / "player.sock").exists()
    with pytest.raises(client.NoPlayer):
        client.connect()


# ------------------------------------------------------------ controls and state
def test_controls_reach_the_player(runtime):
    from gentle_stream import client

    player = client.ensure()
    player.toggle()
    assert not player.playing
    player.play()
    assert player.playing
    player.pause()
    assert not player.playing
    player.set_volume(0.42)
    assert player.volume == pytest.approx(0.42)
    player.play()                                  # paused, nothing is pulled and "now" stands still
    piece = player.now.piece
    player.next()
    wait_for(lambda: player.spectrum(8) is not None and player.now.piece > piece)


def test_polling_returns_the_audible_style_and_the_spectrum(runtime):
    from gentle_stream import client

    player = client.ensure()
    wanted = Style(name="Second Wind", mood="rain on a tin roof", genre="jazz", bpm=110)
    player.set_style(wanted)
    wait_for(lambda: player.spectrum(8) is not None and player.style == wanted)     # rendered first
    wait_for(lambda: player.spectrum(8) is not None and player.now.style == wanted, timeout=20)
    bands = player.spectrum(24)
    assert bands.shape == (24,) and np.all((bands >= 0) & (bands <= 1)) and bands.max() > 0
    assert player.level > 0 and player.backend == "procedural"


def test_a_state_round_trip_is_fast(runtime):
    from gentle_stream import client

    player = client.ensure()
    player.spectrum(64)
    t0 = time.perf_counter()
    for _ in range(50):
        player.spectrum(64)
    assert (time.perf_counter() - t0) / 50 < 0.02   # well under one 15 fps frame


def test_a_stopped_player_makes_polling_fail_and_controls_harmless(runtime):
    from gentle_stream import client

    watcher = client.ensure()
    client.connect().close()                        # stopped from somewhere else
    watcher.toggle()                                # no exception from a key press
    with pytest.raises(ConnectionError):
        watcher.spectrum(8)
    watcher.close()                                 # quitting afterwards is harmless too


# ------------------------------------------------------------ output device
def opened_devices(run):
    """The device of every stream the player opened, in order ("None" is the system default)."""
    return (run.parent / "audio.log").read_text().split()


def remembered(run):
    return json.loads((run.parent / "config" / "gentle-stream" / "audio.json").read_text())["device"]


def test_with_no_device_chosen_the_player_uses_the_system_default(runtime):
    from gentle_stream import client

    player = client.ensure()
    assert (player.device, player.device_missing) == (None, None)
    assert opened_devices(runtime) == ["None"]


def test_the_player_lists_the_output_devices(runtime):
    from gentle_stream import client
    from gentle_stream.audio_devices import Device

    assert client.ensure().devices() == [Device(1, "MacBook Pro Speakers", True),
                                         Device(2, "Studio Display Speakers", False),
                                         Device(3, "BlackHole 2ch", False)]


def test_set_device_switches_live_and_is_remembered(runtime):
    from gentle_stream import client

    player = client.ensure()
    piece = player.now.piece
    player.set_device("studio")
    assert player.device == "Studio Display Speakers" and player.playing
    assert opened_devices(runtime) == ["None", "2"]
    assert remembered(runtime) == "Studio Display Speakers"
    bar = player.now.bar
    wait_for(lambda: player.spectrum(8) is not None and player.now.bar > bar)    # the new stream plays
    assert player.now.piece == piece                                            # the same piece goes on
    player.set_device(None)
    assert player.device is None and opened_devices(runtime)[-1] == "None"
    assert remembered(runtime) is None


def test_the_remembered_device_is_used_by_the_next_player(runtime):
    from gentle_stream import client

    client.ensure().set_device(1)
    client.connect().close()
    player = client.ensure()
    assert (player.device, player.device_missing) == ("MacBook Pro Speakers", None)
    assert opened_devices(runtime)[-1] == "1"


def test_a_remembered_device_that_is_gone_falls_back_to_the_system_default(runtime):
    from gentle_stream import client

    config = runtime.parent / "config" / "gentle-stream"
    config.mkdir(parents=True)
    (config / "audio.json").write_text('{"device": "USB DAC"}')
    player = client.ensure()
    assert (player.device, player.device_missing) == (None, "USB DAC")
    assert opened_devices(runtime) == ["None"]


def test_an_unknown_device_is_refused_and_nothing_changes(runtime):
    from gentle_stream import client

    player = client.ensure()
    with pytest.raises(client.PlayerError) as error:
        player.set_device("nope")
    assert str(error.value) == "no audio output device matches “nope” (run gentle-stream devices to list them)"
    with pytest.raises(client.PlayerError, match="matches several audio output devices"):
        player.set_device("speakers")
    player.spectrum(8)
    assert player.device is None and player.playing and opened_devices(runtime) == ["None"]
    assert not (runtime.parent / "config" / "gentle-stream" / "audio.json").exists()


def test_a_device_that_cannot_be_opened_keeps_the_music_on_the_old_one(runtime):
    from gentle_stream import client

    player = client.ensure()
    player.set_device("studio")
    with pytest.raises(client.PlayerError) as error:
        player.set_device("blackhole")
    assert str(error.value) == "cannot open the audio output: Device unavailable"
    player.spectrum(8)
    assert player.device == "Studio Display Speakers" and player.playing
    assert remembered(runtime) == "Studio Display Speakers"
    bar = player.now.bar
    wait_for(lambda: player.spectrum(8) is not None and player.now.bar > bar)


def test_ctl_actions_still_work_after_switching_the_device(runtime, capsys):
    from gentle_stream import client

    player = client.ensure()
    player.set_device("studio")
    assert run_ctl(capsys, "pause") == (0, "", "")
    assert json.loads(run_ctl(capsys, "status")[1])["playing"] is False
    assert run_ctl(capsys, "toggle") == (0, "", "")
    assert run_ctl(capsys, "next") == (0, "", "")
    assert json.loads(run_ctl(capsys, "status")[1])["playing"] is True
    assert run_ctl(capsys, "stop") == (0, "", "")


# ------------------------------------------------------------ ctl
@pytest.mark.parametrize("action", ["play", "pause", "toggle", "next", "stop"])
def test_ctl_without_a_player_says_nothing_is_playing(runtime, capsys, action):
    assert run_ctl(capsys, action) == (1, "", "gentle-stream: nothing is playing\n")


def test_ctl_status_without_a_player(runtime, capsys):
    assert run_ctl(capsys, "status") == (0, '{"running": false}\n', "")
    assert not runtime.exists() or not (runtime / "player.sock").exists()   # status never starts a player


def test_ctl_controls_a_running_player(runtime, capsys):
    from gentle_stream import client

    player = client.ensure()
    player.set_style(Style(name="Café Night", mood="late café", genre="jazz"))
    wait_for(lambda: player.spectrum(8) is not None and player.now.style.name == "Café Night", timeout=20)
    code, out, err = run_ctl(capsys, "status")
    assert (code, err) == (0, "") and out.endswith("\n") and out.count("\n") == 1
    assert json.loads(out) == {"running": True, "playing": True, "name": "Café Night", "genre": "jazz",
                               "mood": "late café"}
    assert list(json.loads(out)) == ["running", "playing", "name", "genre", "mood"]
    assert run_ctl(capsys, "pause") == (0, "", "")
    assert json.loads(run_ctl(capsys, "status")[1])["playing"] is False
    assert run_ctl(capsys, "toggle") == (0, "", "")
    assert json.loads(run_ctl(capsys, "status")[1])["playing"] is True
    assert run_ctl(capsys, "next") == (0, "", "")
    assert run_ctl(capsys, "play") == (0, "", "")
    pid = player.pid
    assert run_ctl(capsys, "stop") == (0, "", "")
    assert not alive(pid) or wait_for(lambda: not alive(pid)) is None
    assert run_ctl(capsys, "status") == (0, '{"running": false}\n', "")


# ------------------------------------------------------------ ctl --json machine interface
def test_ctl_json_status_and_volume_against_a_running_player(runtime, capsys):
    from gentle_stream import client

    player = client.ensure()
    code, out, err = run_ctl_json(capsys, ["status"])
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["running"] is True and data["playing"] is True
    assert 0 <= data["volume"] <= 100

    code, out, err = run_ctl_json(capsys, ["volume", "40"])
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["volume"] == 40
    checker = client.connect()
    assert checker.volume == pytest.approx(0.4)   # the real player moved, not an assumed value
    checker.detach()
    player.close()


def test_ctl_json_volume_rejects_out_of_range_without_changing_the_player(runtime, capsys):
    from gentle_stream import client

    player = client.ensure()
    before = player.volume
    code, out, err = run_ctl_json(capsys, ["volume", "101"])
    assert code == 1
    assert json.loads(out)["error"]["code"] == "invalid_request"
    checker = client.connect()
    assert checker.volume == before
    checker.detach()
    player.close()


def test_ctl_json_mood_queues_the_style(runtime, capsys, monkeypatch):
    from gentle_stream import client

    class FakeShell:
        def __init__(self, binary=None, model=None):
            self.calls = []

        def compose(self, mood, current, recent=()):
            self.calls.append((mood, current, recent))
            return Style.from_dict({"name": "Summer Storm", "genre": "jazz", "mood": mood}, current), None

    shell = FakeShell()
    monkeypatch.setattr("gentle_stream.bridge.GentleShell", lambda binary=None, model=None: shell)

    player = client.ensure()
    code, out, err = run_ctl_json(capsys, ["mood", "storm"])
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["mood"] == "storm"
    assert data["name"] == "Summer Storm" and data["genre"] == "jazz"
    assert shell.calls[0][0] == "storm"
    assert shell.calls[0][2] == (Style().brief(),)             # what the player played, to write something else

    watcher = client.connect()
    wait_for(lambda: watcher.spectrum(8) is not None and watcher.style.name == "Summer Storm", timeout=20)
    assert watcher.style.mood == "storm"
    watcher.detach()
    player.close()


def test_ctl_json_start_attaches_or_starts_the_player(runtime, capsys):
    from gentle_stream import client

    code, out, err = run_ctl_json(capsys, ["start"])   # nothing playing: start one (fake audio, no model call)
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["running"] is True and data["playing"] is True
    assert 0 <= data["volume"] <= 100
    pid = client.connect().pid

    code, out, err = run_ctl_json(capsys, ["start"])   # already playing: attach to the same player
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["running"] is True
    checker = client.connect()
    assert checker.pid == pid                        # no second player
    checker.close()
    wait_for(lambda: not alive(pid))


# ------------------------------------------------------------ saved pieces over the socket
def test_the_state_answers_how_to_play_the_audible_piece_again(runtime):
    from importlib.metadata import version

    from gentle_stream import client

    player = client.ensure()
    now = player.request("state")["now"]
    assert list(now) == ["style", "piece", "bar", "seed", "engine", "playlist", "groove", "grooves"]
    assert type(now["seed"]) is int and now["engine"] == version("gentle-stream") and now["playlist"] is None
    player.request("play_piece", style=now["style"], seed=now["seed"])
    wait_for(lambda: player.request("state")["now"]["piece"] > now["piece"])
    again = player.request("state")["now"]
    assert (again["style"], again["seed"]) == (now["style"], now["seed"])


def test_a_playlist_is_played_over_the_socket(runtime):
    from gentle_stream import client

    player = client.ensure()
    pieces = [{"style": Style(name="One").to_dict(), "seed": 1}, {"style": Style(name="Two").to_dict(), "seed": 2}]
    player.request("play_playlist", name="Night", pieces=pieces)
    wait_for(lambda: player.request("state")["now"]["playlist"] == "Night")
    now = player.request("state")["now"]
    assert (now["style"]["name"], now["seed"]) == ("One", 1)


@pytest.mark.parametrize("cmd, args", [
    ("play_piece", {"style": {}, "seed": -1}), ("play_piece", {"style": {}, "seed": True}),
    ("play_piece", {"style": {}, "seed": "7"}), ("play_piece", {"style": [], "seed": 7}),
    ("play_piece", {"style": {}}), ("play_playlist", {"name": "Night", "pieces": []}),
    ("play_playlist", {"name": "Night", "pieces": [{"style": {}}]}), ("play_playlist", {"name": 3, "pieces": [{}]}),
])
def test_a_malformed_piece_is_refused_and_the_music_goes_on(runtime, cmd, args):
    from gentle_stream import client

    player = client.ensure()
    seed = player.request("state")["now"]["seed"]
    with pytest.raises(client.PlayerError, match="bad request"):
        player.request(cmd, **args)
    now = player.request("state")["now"]
    assert (now["seed"], now["piece"]) == (seed, 1)


# ------------------------------------------------------------ grooves
def test_the_state_answers_the_groove_and_the_choices_and_sets_one(runtime, capsys):
    from gentle_stream import client
    from gentle_stream.genres import REGISTRY

    player = client.ensure()
    now = player.request("state")["now"]
    grooves = [{"name": n, "description": g.description} for n, g in REGISTRY["lofi"].grooves.items()]
    assert now["groove"] is None and now["grooves"] == grooves
    code, out, err = run_ctl_json(capsys, ["groove", "half-time"])
    assert (code, err) == (0, "")
    assert json.loads(out) == {"ok": True, "genre": "lofi", "groove": "half-time", "grooves": grooves}
    wait_for(lambda: player.request("state")["now"]["groove"] == "half-time")
    later = player.request("state")["now"]
    assert (later["seed"], later["piece"]) == (now["seed"], now["piece"])        # the same piece goes on
    assert later["style"] == {**now["style"], "groove": "half-time"}
    assert json.loads(run_ctl_json(capsys, ["grooves"])[1])["groove"] == "half-time"
    with pytest.raises(client.PlayerError, match="bad request: lofi has no groove 'polka'"):
        player.request("set_groove", groove="polka")
    player.set_style(Style(genre="jazz"))
    wait_for(lambda: player.request("state")["now"]["style"]["genre"] == "jazz")
    now = player.request("state")["now"]
    assert (now["groove"], now["grooves"]) == (None, [])


# ------------------------------------------------------------ written songs over the socket
def test_a_song_is_adjusted_where_it_is_and_the_state_answers_the_last_pieces(runtime):
    from dataclasses import replace

    from gentle_stream import client
    from tests.test_song import SCORE, SONG

    player = client.ensure()
    style = Style.from_dict({"name": "Mine", "bpm": 140, "song": SCORE})
    player.set_style(style)
    wait_for(lambda: player.request("state")["now"]["style"]["name"] == "Mine")
    before = player.request("state")
    assert before["now"]["style"]["song"] == SONG.to_dict()
    assert before["recent"][-1] == style.brief()
    player.set_style(replace(style, drums="none"))
    wait_for(lambda: player.request("state")["now"]["style"]["drums"] == "none")
    now = player.request("state")["now"]
    assert (now["seed"], now["piece"], now["style"]["song"]) == (before["now"]["seed"], before["now"]["piece"], SONG.to_dict())
    assert now["bar"] >= before["now"]["bar"]
