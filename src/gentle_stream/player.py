"""Real-time playback: a producer thread renders bars ahead of time and the audio callback only copies samples.

The callback never synthesizes, and it never runs on the device's real-time thread: a writer thread calls it and
hands each block to PortAudio (see `_WriterStream`). It pulls from a short queue of rendered bars, applies a
smoothed gain (so play, pause and volume never click) and records level/spectrum data for the TUI. "Now playing"
follows the bar that is actually audible, not the one being rendered.

The output device can change while playing: a new stream is opened on it before the old one stops, and both read the
same queue, so the piece goes on where it was.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np

from .engine import SR, Engine
from .style import Style

RAMP_SECONDS = 0.03
CROSSFADE_SECONDS = 0.08
SPECTRUM_SIZE = 8192                   # ~0.19 s of output: fine enough for narrow low bands
SPECTRUM_RANGE = (50.0, 10000.0)       # Hz covered by the bar; the master low-pass leaves little above
SPECTRUM_MIN_BINS = 3.0                # narrow low bands average at least this many FFT bins
SPECTRUM_TILT = 3.0                    # dB per octave around 1 kHz: pink noise (and most music) reads flat
SPECTRUM_FLOOR, SPECTRUM_DB = -96.0, 60.0   # dB shown as empty, and the dB span up to a full column
SPECTRUM_FALL = 0.12                   # how much a column may drop per call; rises are immediate


@dataclass(frozen=True)
class NowPlaying:
    style: Style
    piece: int
    bar: int
    seed: int | None = None       # with `style`, plays the same notes again
    playlist: str | None = None   # the playlist it belongs to


@dataclass
class _Chunk:
    audio: np.ndarray
    meta: NowPlaying


def settle(level: np.ndarray, shown: np.ndarray) -> np.ndarray:
    """Spectrum columns rise at once and fall by at most SPECTRUM_FALL from what was `shown` last time."""
    return np.maximum(level, shown - SPECTRUM_FALL) if shown.shape == level.shape else level


class _WriterStream:
    """A sounddevice output fed by blocking writes from an ordinary thread.

    A Python callback would run on the device's real-time I/O thread and wait there for the GIL. When it is late,
    CoreAudio overloads the whole device ("client timeout"): on an interface that is also the microphone, every
    application loses input and output until the music pauses. With blocking writes PortAudio's own buffer feeds
    the device, so a late Python thread costs only a moment of our own silence.
    """

    def __init__(self, callback, blocksize: int, channels: int, dtype: str, **kw):
        import sounddevice as sd

        self._stream = sd.OutputStream(blocksize=blocksize, channels=channels, dtype=dtype, **kw)
        self._callback = callback
        self._block = np.zeros((blocksize, channels), dtype=dtype)
        self._stopping = threading.Event()
        self._aborting = threading.Event()
        self._writer = threading.Thread(target=self._write, name="gentle-stream-writer", daemon=True)
        self._close_lock = threading.Lock()
        self._closing = False

    def start(self) -> None:
        self._stream.start()
        self._writer.start()

    def _write(self) -> None:
        while not self._stopping.is_set():
            self._callback(self._block, len(self._block), None, None)
            if self._aborting.is_set():  # a graceful stop still writes the block already consumed
                return
            try:
                self._stream.write(self._block)      # blocks until the device has room
            except Exception:
                if not self._stopping.is_set():
                    raise
                return  # abort can interrupt a pending write with a PortAudio error

    def stop(self) -> None:
        self._stopping.set()
        if self._writer.is_alive():
            self._writer.join(timeout=0.1)
            if self._writer.is_alive():
                self._aborting.set()
                self._stream.abort()  # a disconnected device may never drain
                self._writer.join(timeout=0.5)
                return
        self._stream.stop()

    def close(self) -> None:
        with self._close_lock:
            if self._closing:
                return
            self._closing = True
        if self._writer.is_alive():  # abort timed out: keep the handle alive until write returns
            threading.Thread(target=self._close_after_write, name="gentle-stream-closer", daemon=True).start()
        else:
            self._stream.close()

    def _close_after_write(self) -> None:
        self._writer.join()
        self._stream.close()


def _default_stream(**kw):
    return _WriterStream(**kw)


class Player:
    def __init__(self, engine: Engine, stream_factory=_default_stream, prebuffer: float = 1.0,
                 blocksize: int = 1024, volume: float = 0.8, device=None):
        self.engine = engine
        self._factory = stream_factory
        self._prebuffer = int(prebuffer * engine.sr)
        self._blocksize = blocksize
        self._lock = threading.Lock()          # guards the chunk queue (held briefly by the callback)
        self._render_lock = threading.Lock()   # one bar render + enqueue at a time; next() waits for it
        self._stream_lock = threading.Lock()   # one open/swap/close of the output stream at a time
        self.device = device             # sounddevice device (index or name); None is the system default
        self.device_missing: str | None = None   # the interface of the background player; never set here
        self._chunks: deque[_Chunk] = deque()
        self._offset = 0                 # read position inside the first chunk
        self._buffered = 0               # samples queued and not yet played
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._producer = threading.Thread(target=self._produce, name="gentle-stream-producer", daemon=True)
        self._stream = None
        self.playing = True
        self.volume = float(np.clip(volume, 0, 1))
        self._gain = 0.0
        self.position = 0                # samples played since start
        self.underruns = 0
        self.level = 0.0
        self._tail = np.zeros(SPECTRUM_SIZE, dtype=np.float32)
        self._window = np.hanning(SPECTRUM_SIZE).astype(np.float32)
        self._shown = np.zeros(0)        # last spectrum() result, for the gentle fall
        self.now = NowPlaying(engine.style, engine.piece, 0, engine.seed)

    # ------------------------------------------------------------ lifecycle
    def _open(self, device):
        return self._factory(samplerate=self.engine.sr, channels=2, dtype="float32", blocksize=self._blocksize,
                             latency="high", device=device, callback=self._callback)

    def start(self) -> None:
        """Open the output stream and start rendering; calling it again is a no-op."""
        with self._stream_lock:
            if self._stream is not None:
                return
            self._stream = self._open(self.device)
            self._producer.start()
            deadline = time.monotonic() + 5
            while self._buffered == 0 and self._producer.is_alive() and time.monotonic() < deadline:
                time.sleep(0.005)    # the first bar is ready before the device starts pulling
            self._stream.start()

    def close(self) -> None:
        self._stopping.set()
        self._wake.set()
        with self._stream_lock:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        if self._producer.is_alive():
            self._producer.join(timeout=5)

    def set_device(self, device) -> None:
        """Play on `device` (None: the system default) from now on, without restarting the piece.

        The new stream is opened first: if that fails, the error is raised and the old one keeps playing. Then the
        old one stops and the new one starts on the same queue; if it cannot start, the old device is reopened
        and the error raised. Before start() (or after close()) the device is only remembered for the next start.
        If the old device cannot come back either, the player is silent until a later switch opens a device.
        """
        with self._stream_lock:
            if self._producer.ident is None or self._stopping.is_set():
                self.device = device
                return
            new = self._open(device)
            old, self._stream = self._stream, None
            if old is not None:   # None: a previous switch lost both devices
                old.stop()     # returns once its callback has finished: never two callbacks at a time
                old.close()
            try:
                new.start()
            except Exception as e:
                new.close()
                try:
                    back = self._open(self.device)
                except Exception:
                    raise e from None   # the old device is gone too: report why the switch failed
                try:
                    back.start()
                except Exception:
                    back.close()
                    raise e from None
                self._stream = back
                raise
            self._stream, self.device = new, device

    # ------------------------------------------------------------ controls
    def play(self) -> None:
        self.playing = True

    def pause(self) -> None:
        self.playing = False

    def toggle(self) -> None:
        self.playing = not self.playing

    def set_volume(self, volume: float) -> None:
        self.volume = float(np.clip(volume, 0, 1))

    def set_style(self, style: Style) -> None:
        """The new style starts at the next rendered bar, after the audio already buffered."""
        self.engine.queue_style(style)

    def set_groove(self, groove: str) -> None:
        """The same piece moves to `groove` at the next rendered bar. ValueError when its genre does not have it."""
        genre = self.engine.genre
        if groove not in genre.grooves:
            raise ValueError(f"{genre.name} has no groove {groove!r}")
        self.engine.queue_groove(groove)

    def next(self) -> None:
        """A new piece with the same mood (in a playlist, its next piece), right away."""
        self._start_now(self.engine.queue_next)

    def play_piece(self, style: Style, seed: int) -> None:
        """Play the piece `style` and `seed` give, right away; the ones after it are new, with its mood."""
        self._start_now(lambda: self.engine.queue_style(style, seed))
        self.play()

    def play_playlist(self, name: str, pieces: Iterable[tuple[Style, int]]) -> None:
        """Play every (style, seed) of a playlist, right away: each piece whole, in order and around again."""
        self._start_now(lambda: self.engine.queue_playlist(name, pieces))
        self.play()

    def _start_now(self, queue: Callable[[], None]) -> None:
        """Start the piece `queue` asks the engine for: its first bar is rendered now and crossfaded over the
        pending audio of the old piece, which is dropped. No gap, no jump."""
        with self._render_lock:  # waits for a bar being rendered, so no old bar can be queued after this
            queue()
            audio = self.engine.render_bar()
            meta = self._rendered()
            fade = min(int(CROSSFADE_SECONDS * self.engine.sr), len(audio))
            ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            audio[:fade] *= ramp
            with self._lock:
                old = self._pending(fade)
                audio[:len(old)] += old * ramp[::-1][:len(old)]
                self._chunks.clear()
                self._chunks.append(_Chunk(audio, meta))
                self._offset = 0
                self._buffered = len(audio)
        self._wake.set()

    def _rendered(self) -> NowPlaying:
        """What the bar just rendered belongs to. Caller holds _render_lock."""
        e = self.engine
        return NowPlaying(e.style, e.piece, e.bar - 1, e.seed, e.playlist)

    def _pending(self, n: int) -> np.ndarray:
        """The next `n` queued samples (fewer if less is queued), without consuming them. Caller holds _lock."""
        parts, need, offset = [], n, self._offset
        for c in self._chunks:
            part = c.audio[offset:offset + need]
            parts.append(part)
            need -= len(part)
            offset = 0
            if need <= 0:
                break
        return np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.float32)

    @property
    def buffered_seconds(self) -> float:
        return self._buffered / self.engine.sr

    @property
    def style(self) -> Style:
        """The style being rendered, which may not be audible yet: the base for the next mood."""
        return self.engine.style

    @property
    def recent(self) -> tuple[str, ...]:
        """The last pieces in a few words, oldest first: what a new song should not sound like."""
        return self.engine.recent

    def detach(self) -> None:
        """Leave the music playing without this app; an in-process player cannot outlive it, so it closes."""
        self.close()

    def devices(self) -> list:
        """The audio output devices (`audio_devices.Device`)."""
        from .audio_devices import output_devices

        return output_devices()

    def spectrum(self, bands: int = 32) -> np.ndarray:
        """`spectrum_levels`, with columns that rise at once and fall gently between calls. Runs on the UI thread."""
        self._shown = settle(self.spectrum_levels(bands), self._shown)
        return self._shown

    def spectrum_levels(self, bands: int = 32) -> np.ndarray:
        """Log-spaced band levels of the latest output, scaled to 0..1 for display.

        Each band is the mean power over its frequency range, integrated from the FFT with fractional bins, so a
        band narrower than one bin still gets a value and wide high bands are averaged instead of merged. A tilt
        of SPECTRUM_TILT dB/octave makes pink noise flat. Stateless, so any thread may call it.
        """
        df = self.engine.sr / SPECTRUM_SIZE
        x = self._tail * self._window
        power = np.abs(np.fft.rfft(x)) ** 2 * (2 / self._window.sum()) ** 2
        # bin k covers [(k - 0.5) df, (k + 0.5) df]; interpolating the running sum integrates fractional bins
        cum = np.concatenate([[0.0], np.cumsum(power)])
        cum_freqs = (np.arange(len(cum)) - 0.5) * df
        edges = np.geomspace(*SPECTRUM_RANGE, bands + 1)
        centers = np.sqrt(edges[:-1] * edges[1:])
        width = np.maximum(np.diff(edges), SPECTRUM_MIN_BINS * df)
        lo = (edges[:-1] + edges[1:] - width) / 2
        hi = lo + width
        mean = (np.interp(hi, cum_freqs, cum) - np.interp(lo, cum_freqs, cum)) / ((hi - lo) / df)
        db = 10 * np.log10(mean + 1e-12) + SPECTRUM_TILT * np.log2(centers / 1000)
        return np.clip((db - SPECTRUM_FLOOR) / SPECTRUM_DB, 0, 1)

    # ------------------------------------------------------------ threads
    def _produce(self) -> None:
        while not self._stopping.is_set():
            if self._buffered < self._prebuffer:
                with self._render_lock:
                    audio = self.engine.render_bar()
                    meta = self._rendered()
                    with self._lock:
                        self._chunks.append(_Chunk(audio, meta))
                        self._buffered += len(audio)
            else:
                self._wake.wait(0.05)
                self._wake.clear()

    def _pull(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, 2), dtype=np.float32)
        got = 0
        with self._lock:
            while got < frames and self._chunks:
                c = self._chunks[0]
                take = min(frames - got, len(c.audio) - self._offset)
                out[got:got + take] = c.audio[self._offset:self._offset + take]
                self.now = c.meta
                got += take
                self._offset += take
                if self._offset >= len(c.audio):
                    self._chunks.popleft()
                    self._offset = 0
            self._buffered -= got
        if got < frames:
            self.underruns += 1
        self.position += frames
        return out

    def _callback(self, outdata, frames, time_info, status) -> None:
        target = self.volume if self.playing else 0.0
        if self._gain == 0.0 and target == 0.0 and not self.playing:
            outdata[:] = 0
            self.level = 0.0
            self._tail[:] = 0
            return
        audio = self._pull(frames)
        self._wake.set()
        rate = 1.0 / (RAMP_SECONDS * self.engine.sr)
        diff = target - self._gain
        steps = np.minimum(np.arange(1, frames + 1) * rate, abs(diff))
        gain = (self._gain + np.sign(diff) * steps).astype(np.float32)
        self._gain = float(gain[-1]) if abs(gain[-1] - target) > 1e-6 else target
        outdata[:] = audio * gain[:, None]
        mono = outdata.mean(axis=1)
        self.level = float(np.sqrt(np.mean(mono ** 2)))
        n = min(frames, SPECTRUM_SIZE)
        self._tail = np.concatenate([self._tail[n:], mono[-n:]])
