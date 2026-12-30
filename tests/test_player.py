import threading
import time

import numpy as np
import pytest

from gentle_stream.engine import SR, Engine
from gentle_stream.player import Player
from gentle_stream.style import Style


class FakeStream:
    """Stands in for sounddevice.OutputStream: the test pulls audio by calling the callback."""

    def __init__(self, callback, **kw):
        self.callback, self.kw, self.active = callback, kw, False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        pass

    def pull(self, frames=1024):
        out = np.full((frames, 2), np.nan, dtype=np.float32)
        self.callback(out, frames, None, None)
        return out


def wait_for(cond, timeout=10.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 > timeout:
            raise AssertionError("condition not reached")
        time.sleep(0.01)


@pytest.fixture
def player():
    streams = []

    def factory(**kw):
        streams.append(FakeStream(**kw))
        return streams[-1]

    p = Player(Engine(Style(name="First"), seed=1), stream_factory=factory, prebuffer=0.5)
    p.start()
    wait_for(lambda: p.buffered_seconds >= 0.5)
    yield p, streams[0]
    p.close()


def pull_seconds(stream, seconds):
    return np.concatenate([stream.pull() for _ in range(int(seconds * SR / 1024) + 1)])


def test_opens_a_stereo_float_stream_and_plays_audio(player):
    p, stream = player
    assert stream.active and stream.kw["channels"] == 2 and stream.kw["samplerate"] == SR
    x = pull_seconds(stream, 1.0)
    assert np.all(np.isfinite(x)) and np.max(np.abs(x)) > 0.01
    assert p.playing and p.now.style.name == "First"


def test_keeps_rendering_ahead_of_playback(player):
    p, stream = player
    pull_seconds(stream, 3.0)
    wait_for(lambda: p.buffered_seconds >= 0.5)
    assert p.underruns == 0


def test_pause_fades_to_silence_and_holds_position(player):
    p, stream = player
    pull_seconds(stream, 0.5)
    p.pause()
    pull_seconds(stream, 0.1)                     # the fade-out
    held = p.position
    silent = pull_seconds(stream, 1.0)
    assert not p.playing and np.all(silent == 0) and p.position == held
    p.play()
    assert np.max(np.abs(pull_seconds(stream, 0.5))) > 0.01


def test_toggle_switches_between_play_and_pause(player):
    p, _ = player
    p.toggle()
    assert not p.playing
    p.toggle()
    assert p.playing


def test_next_replaces_pending_audio_with_the_new_piece_right_away(player):
    p, stream = player
    pull_seconds(stream, 0.3)
    p.next()
    assert p._chunks[0].meta.piece == 2 and len(p._chunks) == 1   # old pending bars are gone
    stream.pull()
    assert p.now.piece == 2
    assert p.now.style.name == "First"            # same mood, new piece


def test_next_leaves_no_gap_and_no_jump(player):
    p, stream = player
    pull_seconds(stream, 0.5)
    before = p.underruns
    p.next()
    x = pull_seconds(stream, 0.3)                 # pulled at once, faster than the producer could render
    assert p.underruns == before
    steps = np.abs(np.diff(x, axis=0)).max(axis=1)
    assert steps.max() < 0.05


def test_next_is_click_free(player):
    p, stream = player
    pull_seconds(stream, 0.5)
    before = stream.pull()
    p.next()
    after = stream.pull()
    assert abs(float(after[0, 0]) - float(before[-1, 0])) < 0.05


def test_a_new_style_is_heard_after_the_buffered_audio(player):
    p, stream = player
    p.set_style(Style(name="Second", bpm=110))
    assert p.now.style.name == "First"
    heard = 0.0
    while p.now.style.name == "First":
        assert heard < 10, "the new style was never heard"
        pull_seconds(stream, 0.2)
        heard += 0.2
        time.sleep(0.01)
    assert heard >= 0.5                           # the buffered audio of the old style played first
    assert p.now.style.name == "Second" and p.now.piece == 2


def test_volume_is_clamped_and_scales_the_output(player):
    p, stream = player
    p.set_volume(5)
    assert p.volume == 1.0
    p.set_volume(-1)
    assert p.volume == 0.0
    pull_seconds(stream, 0.1)
    assert np.all(pull_seconds(stream, 0.3) == 0)


def test_level_and_spectrum_follow_the_output(player):
    p, stream = player
    pull_seconds(stream, 1.0)
    assert p.level > 0
    bands = p.spectrum(24)
    assert bands.shape == (24,) and np.all((bands >= 0) & (bands <= 1)) and bands.max() > 0


def test_close_stops_the_stream_and_the_producer(player):
    p, stream = player
    p.close()
    assert not stream.active and not p._producer.is_alive()


def noise_player(color, seed=7):
    """A player whose engine renders broadband noise instead of music, pulled through the fake stream."""
    rng = np.random.default_rng(seed)
    engine = Engine(Style(name="Noise"), seed=1)

    def bar():
        n = SR // 2
        x = rng.standard_normal(n)
        if color == "pink":
            spec = np.fft.rfft(x)
            f = np.fft.rfftfreq(n)
            spec[0] = 0
            spec[1:] /= np.sqrt(f[1:])
            x = np.fft.irfft(spec, n)
        x = 0.1 * x / np.std(x)
        return np.repeat(x[:, None], 2, axis=1).astype(np.float32)

    engine.render_bar = bar
    streams = []
    p = Player(engine, stream_factory=lambda **kw: streams.append(FakeStream(**kw)) or streams[-1], prebuffer=0.5)
    p.start()
    wait_for(lambda: p.buffered_seconds >= 0.5)
    return p, streams[0]


@pytest.mark.parametrize("color", ["white", "pink"])
def test_every_spectrum_band_carries_data_for_broadband_audio(color):
    p, stream = noise_player(color)
    try:
        pull_seconds(stream, 0.5)
        bands = p.spectrum(48)
    finally:
        p.close()
    assert bands.shape == (48,) and np.all(bands <= 1)
    assert np.all(bands > 0.05), f"empty bands: {np.flatnonzero(bands <= 0.05).tolist()}"


def test_spectrum_bands_are_balanced_from_left_to_right():
    p, stream = noise_player("pink")
    try:
        pull_seconds(stream, 0.5)
        bands = p.spectrum(48)
    finally:
        p.close()
    left, right = bands[:24].mean(), bands[24:].mean()
    assert abs(left - right) < 0.08, (left, right)    # pink noise is the reference for music: an even bar
    assert np.abs(np.diff(bands)).mean() < 0.05       # neighbouring columns are similar, no holes or spikes


@pytest.mark.parametrize("device", [None, 4])
def test_the_device_is_fed_by_blocking_writes_and_never_by_a_python_callback(monkeypatch, device):
    """A Python callback runs on the device's real-time thread and waits for the GIL there, which stalls the
    device for every application. The default stream must hand PortAudio no callback and write blocks instead."""
    import sys
    import types

    from gentle_stream.player import _default_stream

    opened = []

    class Output:
        def __init__(self, **kw):
            self.kw, self.writes, self.events = kw, [], []
            opened.append(self)

        def start(self):
            self.events.append("start")

        def write(self, data):
            self.writes.append(data.copy())
            time.sleep(0.001)

        def stop(self):
            self.events.append("stop")

        def close(self):
            self.events.append("close")

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Output))
    calls = []

    def callback(outdata, frames, time_info, status):
        calls.append(frames)
        outdata[:] = len(calls)

    stream = _default_stream(samplerate=44100, channels=2, dtype="float32", blocksize=64, latency="high",
                             device=device, callback=callback)
    out, = opened
    assert out.kw == {"samplerate": 44100, "channels": 2, "dtype": "float32", "blocksize": 64, "latency": "high",
                      "device": device}
    assert out.writes == [] and out.events == []          # nothing plays before start
    stream.start()
    deadline = time.monotonic() + 5
    while len(out.writes) < 3 and time.monotonic() < deadline:
        time.sleep(0.005)
    stream.stop()
    written = len(out.writes)
    stream.close()
    time.sleep(0.02)
    assert written >= 3 and len(out.writes) == written    # stop ends the writes
    assert out.events == ["start", "stop", "close"]
    assert set(calls) == {64}
    for i, block in enumerate(out.writes, start=1):       # each block is what the callback produced, in order
        assert block.shape == (64, 2) and block.dtype == np.float32 and (block == i).all()


@pytest.mark.parametrize("forced", [False, True])
def test_stop_submits_the_in_flight_block_unless_aborted(monkeypatch, forced):
    import sys
    import types

    from gentle_stream.player import _default_stream

    entered, release = threading.Event(), threading.Event()
    events = []

    def callback(data, *args):
        data[:] = 7
        entered.set()
        release.wait(5)

    def abort():
        events.append("abort")
        release.set()

    # Release only once stop has signalled the writer, without racing a sleep against the grace period.
    join = threading.Thread.join

    def on_join(thread, timeout=None):
        if not forced and thread.name == "gentle-stream-writer":
            release.set()
        return join(thread, timeout)

    output = types.SimpleNamespace(start=lambda: None, write=lambda data: events.append(float(data[0, 0])),
                                   abort=abort, stop=lambda: events.append("stop"), close=lambda: events.append("close"))
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=lambda **kw: output))
    monkeypatch.setattr(threading.Thread, "join", on_join)
    stream = _default_stream(callback=callback, blocksize=64, channels=2, dtype="float32")
    stream.start()
    try:
        assert entered.wait(1)
        stream.stop()
    finally:
        release.set()
        stream.close()
    assert events == (["abort", "close"] if forced else [7, "stop", "close"])


def test_stop_aborts_a_stalled_write_before_closing(monkeypatch):
    import sys
    import types

    from gentle_stream.player import _default_stream

    writing, aborted = threading.Event(), threading.Event()
    events = []

    def write(data):
        events.append("write")
        writing.set()
        if aborted.wait(2):
            events.append("unblocked")
            raise OSError("write cancelled")

    output = types.SimpleNamespace(start=lambda: None, write=write, abort=aborted.set,
                                   stop=lambda: events.append("stop"), close=lambda: events.append("close"))
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=lambda **kw: output))
    stream = _default_stream(callback=lambda *args: None, blocksize=64, channels=2, dtype="float32")
    stream.start()
    assert writing.wait(1)
    started = time.monotonic()
    stream.stop()
    stream.close()
    assert time.monotonic() - started < 1
    assert events == ["write", "unblocked", "close"]


def test_close_waits_for_a_write_that_outlives_abort_without_blocking_shutdown(monkeypatch):
    import sys
    import types

    from gentle_stream.player import _default_stream

    writing, release, closed = threading.Event(), threading.Event(), threading.Event()
    events = []

    def write(data):
        writing.set()
        release.wait(5)
        events.append("finished")

    def close():
        events.append("close")
        closed.set()

    output = types.SimpleNamespace(start=lambda: None, write=write, abort=lambda: events.append("abort"), close=close)
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=lambda **kw: output))
    stream = _default_stream(callback=lambda *args: None, blocksize=64, channels=2, dtype="float32")
    stream.start()
    try:
        assert writing.wait(1)
        stream.stop()
        stream.close()
        stream.close()
        assert events == ["abort"]
    finally:
        release.set()
    assert closed.wait(1)
    stream.close()
    assert events == ["abort", "finished", "close"]


# ------------------------------------------------------------ output device
@pytest.fixture
def switchable():
    """A started player whose factory records every stream and refuses the device "broken"."""
    streams = []

    def factory(device=None, **kw):
        if device == "broken":
            raise OSError("Device unavailable")
        streams.append(FakeStream(device=device, **kw))
        return streams[-1]

    p = Player(Engine(Style(name="First"), seed=1), stream_factory=factory, prebuffer=0.5)
    p.start()
    wait_for(lambda: p.buffered_seconds >= 0.5)
    yield p, streams
    p.close()


def test_with_no_device_chosen_the_stream_opens_on_the_system_default(player):
    p, stream = player
    assert p.device is None and stream.kw["device"] is None


def test_a_device_chosen_before_start_is_the_one_opened():
    streams = []
    p = Player(Engine(Style(name="First"), seed=1), stream_factory=lambda **kw: streams.append(FakeStream(**kw))
               or streams[-1], prebuffer=0.3, device=4)
    p.set_device(5)                                # not started yet: only remembered
    assert streams == []
    p.start()
    try:
        assert len(streams) == 1 and streams[0].kw["device"] == 5 and p.device == 5
    finally:
        p.close()


def test_set_device_moves_the_music_to_a_new_stream_without_restarting_the_piece(switchable):
    p, streams = switchable
    old = streams[0]
    pull_seconds(old, 0.5)
    now, position = p.now, p.position
    p.set_device(2)
    assert len(streams) == 2 and streams[1].kw["device"] == 2 and p.device == 2
    assert streams[1].active and not old.active
    assert p.buffered_seconds > 0                  # the queued audio was kept
    x = pull_seconds(streams[1], 0.3)
    assert np.max(np.abs(x)) > 0.01 and p.now.piece == now.piece and p.position > position
    assert p.underruns == 0


def test_a_device_that_cannot_be_opened_leaves_the_old_stream_playing(switchable):
    p, streams = switchable
    with pytest.raises(OSError, match="Device unavailable"):
        p.set_device("broken")
    assert len(streams) == 1 and streams[0].active and p.device is None
    assert np.max(np.abs(pull_seconds(streams[0], 0.5))) > 0.01


def test_a_new_stream_that_fails_to_start_brings_the_old_device_back(switchable):
    p, streams = switchable
    real = FakeStream.start

    def start(self):
        if self.kw.get("device") == 9:
            raise OSError("cannot start")
        real(self)

    FakeStream.start = start
    try:
        with pytest.raises(OSError, match="cannot start"):
            p.set_device(9)
    finally:
        FakeStream.start = real
    assert p.device is None and streams[-1].kw["device"] is None and streams[-1].active
    assert np.max(np.abs(pull_seconds(streams[-1], 0.3))) > 0.01


def test_switching_while_closing_never_leaves_a_stream_open(switchable):
    p, streams = switchable
    t = threading.Thread(target=lambda: [p.set_device(i % 3) for i in range(20)])
    t.start()
    p.close()
    t.join(5)
    assert not any(s.active for s in streams)


def test_a_switch_after_the_stream_was_lost_opens_the_new_device(switchable):
    p, streams = switchable
    real = FakeStream.start

    def start(self):
        if self.kw.get("device") == 9:
            raise OSError("cannot start")          # the new device fails to start...
        real(self)

    factory = p._factory

    def gone(device=None, **kw):
        if device is None:
            raise OSError("Device unavailable")    # ...and the old one was unplugged meanwhile
        return factory(device=device, **kw)

    FakeStream.start, p._factory = start, gone
    try:
        with pytest.raises(OSError, match="cannot start"):
            p.set_device(9)
    finally:
        FakeStream.start = real
    assert not any(s.active for s in streams)      # silent now: the error was raised, not swallowed
    p.set_device(2)
    assert streams[-1].kw["device"] == 2 and streams[-1].active and p.device == 2
    assert np.max(np.abs(pull_seconds(streams[-1], 0.3))) > 0.01


def test_concurrent_switches_keep_one_stream_and_exact_audio():
    lock, state = threading.Lock(), {"active": 0, "max": 0}
    pulled, rendered = [], []

    class Threaded(FakeStream):
        def start(self):
            with lock:
                state["active"] += 1
                state["max"] = max(state["max"], state["active"])
            self.active, self._halt = True, threading.Event()

            def run():
                while not self._halt.is_set():
                    self.pull()
                    time.sleep(0.005)

            self._t = threading.Thread(target=run, daemon=True)
            self._t.start()

        def stop(self):
            if self.active:
                self._halt.set()
                self._t.join()
                self.active = False
                with lock:
                    state["active"] -= 1

    streams = []
    p = Player(Engine(Style(name="First"), seed=1), stream_factory=lambda **kw: streams.append(Threaded(**kw))
               or streams[-1], prebuffer=0.5)
    pull, render = p._pull, p.engine.render_bar
    p._pull = lambda n: pulled.append(pull(n)) or pulled[-1]
    p.engine.render_bar = lambda: rendered.append(render()) or rendered[-1]
    p.start()
    ts = [threading.Thread(target=lambda: [p.set_device(i % 3) for i in range(40)]) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    p.close()
    out = np.concatenate(pulled)
    assert state["max"] == 1 and not any(s.active for s in streams)
    assert p.underruns == 0 and np.array_equal(out, np.concatenate(rendered)[:len(out)])


# ------------------------------------------------------------ saved pieces
def test_now_names_the_seed_of_the_audible_piece_not_of_the_one_rendered_ahead(player):
    p, stream = player
    pull_seconds(stream, 0.3)
    audible = p.engine.seed
    p.set_style(Style(name="Ahead"))
    wait_for(lambda: pull_seconds(stream, 0.05) is not None and p.engine.style.name == "Ahead")
    assert p.engine.seed != audible
    assert (p.now.style.name, p.now.seed) == ("First", audible)


def test_play_piece_starts_right_away_with_its_seed_and_resumes_a_paused_player(player):
    p, stream = player
    pull_seconds(stream, 0.3)
    p.pause()
    p.play_piece(Style(name="Saved"), 77)
    assert p.playing
    stream.pull()
    assert (p.now.style.name, p.now.seed, p.now.bar) == ("Saved", 77, 0)


def test_play_playlist_starts_right_away_on_its_first_piece(player):
    p, stream = player
    p.play_playlist("Night", [(Style(name="One"), 1), (Style(name="Two"), 2)])
    stream.pull()
    assert (p.now.style.name, p.now.seed, p.now.playlist) == ("One", 1, "Night")
    p.next()
    stream.pull()
    assert (p.now.style.name, p.now.seed) == ("Two", 2)
