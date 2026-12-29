"""Lo-fi, the default genre: a streaming port of the procedural `lofi_mel.py` bed used for the YouTube videos.

Felt piano / rhodes / nylon / pad over soft strums, sub bass, dusty swung drums, vinyl crackle, a small room and
tape wow. With the samples backend the tonal voices and drums are FluidR3_GM (`samples.SampleInstruments`).
"""
from __future__ import annotations

import numpy as np

from ..arranger import swung
from ..synth import SR, bp, hp, lp, mtof
from .base import SONG_CENTER, Genre, Groove, Master, song_chords, song_voicing

KICK_PATTERNS = ((0, 2), (0, 1.5), (0, 2.5), (0, 1.5, 2))  # quarter-note beats, 0-based
MASTER_GAIN = 1.6
# grooves: gain at velocity 1 and pan of each drum voice
DRUM_MIX = {"kick": (0.42, 0.0), "brush": (0.20, 0.08), "rim": (0.12, -0.1), "hat": (0.05, -0.3),
            "maraca": (0.07, 0.3), "conga": (0.13, -0.2)}
SONG_DRUMS = {"snare": "brush", "shaker": "maraca"}   # a written song's voices under another name here
GHOST_GAIN = {"soft": 0.0, "lofi": 1.0, "busy": 1.4}   # Style.drums: how much of a groove's ghost notes is heard
ANTICIPATION = 1.75   # from this beat on a groove plays the chord of beats 3-4 (a push of one 16th)
HUMAN = 0.004         # seconds of random timing spread


def _eighths(*velocities):
    return tuple((i / 2, v) for i, v in enumerate(velocities) if v)


def _sixteenths(*velocities):
    return tuple((i / 4, v) for i, v in enumerate(velocities) if v)


def _triplets(*velocities):
    return tuple((i / 3, v) for i, v in enumerate(velocities) if v)


GROOVES = {
    # kick and bass speak together, the snare cracks on 2 and 4, swung 16ths in between
    "boom-bap": Groove(
        "classic head-nod: snare on 2 and 4, syncopated kick with the bass locked to it, 8th hats, swung 16ths, chord stabs",
        drums=({"kick": ((0, 1), (1.75, .45), (2.5, .85)), "brush": ((1, 1), (3, 1)),
                "hat": _eighths(1, .6, .85, .6, 1, .6, .85, .6)},
               {"kick": ((0, 1), (1.5, .65), (2.5, .85)), "brush": ((1, 1), (2.25, .2), (3, 1), (3.75, .25)),
                "hat": (*_eighths(1, .6, .85, .6, 1, .6, .85, .6), (3.75, .35))}),
        bass=(((0, 1.4, "root", 1), (2.5, .9, "root", .8), (3.5, .5, "approach", .7)),
              ((0, 1.2, "root", 1), (1.5, .7, "root", .7), (2.5, .9, "fifth", .75), (3.5, .5, "approach", .7))),
        chords=(((0, 1.3, 1), (2.5, 1.2, .7)), ((0, 1.2, 1), (1.5, .8, .6), (2.5, 1.2, .7))),
        swing=.045),
    # twice as slow to the body: one snare per bar, quarter hats, everything rings
    "half-time": Groove(
        "slow and heavy: a single snare on beat 3, sparse kick, quarter-note hats, long bass and held chords",
        drums=({"kick": ((0, 1), (.75, .4)), "brush": ((2, 1),), "hat": ((0, 1), (1, .7), (2, .9), (3, .7))},
               {"kick": ((0, 1), (2.75, .7)), "brush": ((2, 1), (3.75, .2)),
                "hat": ((0, 1), (1, .7), (2, .9), (3, .7), (3.5, .4), (3.75, .3))}),
        bass=(((0, 3.4, "root", 1), (3.5, .5, "approach", .6)), ((0, 2.6, "root", 1), (2.75, 1.2, "fifth", .7))),
        chords=(((0, 3.9, 1),), ((0, 3.9, 1),))),
    # the backbeat drags, the kick stumbles on late 16ths against straight hats
    "laid-back": Groove(
        "drunken and lazy: snare dragging behind 2 and 4, kick tumbling on late 16ths, chords pushed off the beat",
        drums=({"kick": ((0, 1), (1.75, .75), (2.25, .8)), "brush": ((1, 1), (2.75, .22), (3, 1)),
                "hat": _eighths(.9, .8, .9, .8, .9, .8, .9, .8)},
               {"kick": ((0, 1), (.75, .6), (2.25, .85), (3.5, .45)), "brush": ((1, 1), (1.75, .22), (3, 1)),
                "hat": ((0, .9), (.5, .8), (1, .9), (1.25, .35), (1.5, .8), (2.5, .8), (3, .9), (3.5, .8))}),
        bass=(((0, .8, "root", 1), (1.75, .4, "root", .7), (2.25, 1.1, "fifth", .8), (3.75, .25, "approach", .6)),
              ((0, .6, "root", 1), (.75, 1.3, "root", .75), (2.25, 1.3, "root", .8), (3.75, .25, "approach", .6))),
        chords=(((.5, 1.1, .85), (1.75, 1.7, .9)), ((.5, 1.4, .9), (2.75, 1.1, .75))),
        swing=.07, late={"brush": .055, "kick": .02, "bass": .03}),
    # two bars of 6/8 inside each bar: every beat is three
    "six-eight": Groove(
        "a brushed waltz sway in 6/8: triplet hats, soft brushes on the second pulse, bass on one, chords answering",
        drums=({"kick": ((0, .9), (2, .75)), "brush": ((1, .7), (3, .7)),
                "hat": _triplets(1, .5, .6, .8, .5, .6, .9, .5, .6, .8, .5, .6)},
               {"kick": ((0, .9), (5 / 3, .35), (2, .75)), "brush": ((1, .7), (3, .7), (11 / 3, .25)),
                "hat": _triplets(1, .5, .6, .8, .5, .6, .9, .5, .6, .8, .5, .6)}),
        bass=(((0, 1.6, "root", 1), (2, 1.5, "fifth", .75), (11 / 3, 1 / 3, "approach", .6)),
              ((0, 1.9, "root", 1), (2, 1.5, "root", .75), (11 / 3, 1 / 3, "approach", .6))),
        chords=(((1 / 3, .6, .8), (1, .6, .65), (7 / 3, .6, .75), (3, .6, .6)),
                ((1 / 3, .6, .8), (1, .6, .65), (7 / 3, 1.5, .75))),
        grid=.5, swing=.4),   # past the cap: melody 8ths always fall on the triplet
    # no backbeat: the clave of the rim and the guitar carries it
    "bossa": Groove(
        "bossa-tinged: rim clave instead of a snare, heartbeat kick, running shaker, root-fifth bass, syncopated chords",
        drums=({"kick": ((0, .8), (1.75, .5), (2, .8), (3.75, .5)), "rim": ((0, .9), (.75, .8), (1.5, .9), (2.5, .8), (3.25, .9)),
                "maraca": _sixteenths(1, .4, .7, .4, .9, .4, .7, .4, 1, .4, .7, .4, .9, .4, .7, .4)},
               {"kick": ((0, .8), (1.75, .5), (2, .8), (3.75, .5)), "rim": ((.5, .8), (1.25, .9), (2, .9), (2.75, .8), (3.5, .9)),
                "maraca": _sixteenths(1, .4, .7, .4, .9, .4, .7, .4, 1, .4, .7, .4, .9, .4, .7, .4)}),
        bass=(((0, 1.6, "root", 1), (1.75, .25, "fifth", .6), (2, 1.6, "fifth", .85), (3.75, .25, "approach", .6)),) * 2,
        chords=(((0, .6, .9), (.75, .6, .7), (1.5, .9, .8), (2.5, .6, .7), (3.25, .7, .8)),
                ((0, .4, .8), (.5, .6, .7), (1.25, .6, .8), (2, .6, .9), (2.75, .6, .7), (3.5, .5, .8)))),
    # the pulse never stops; everything else dances on the off-beats
    "four-floor": Groove(
        "soft house pulse: kick on every beat, hats on the off-beats, light rim on 2 and 4, bouncing off-beat bass",
        drums=({"kick": ((0, .85), (1, .75), (2, .85), (3, .75)), "rim": ((1, .8), (3, .8)),
                "hat": ((.5, 1), (1.5, 1), (2.5, 1), (3.5, 1), (.75, .3), (2.75, .3))},
               {"kick": ((0, .85), (1, .75), (2, .85), (3, .75)), "rim": ((1, .8), (3, .8), (3.75, .4)),
                "hat": ((.5, 1), (1.5, 1), (2.5, 1), (3.5, 1), (1.75, .3), (3.25, .3))}),
        bass=(((0, .4, "root", .9), (.5, .4, "root", .7), (1.5, .4, "root", .8), (2.5, .4, "fifth", .75),
               (3.5, .5, "approach", .75)),) * 2,
        chords=(((.75, .5, .8), (1.5, 1.1, .7), (3.25, .6, .6)), ((.75, .5, .8), (2.5, 1.3, .75))),
        swing=.02),
    # kick and snare trade dotted 8ths, so the backbeat only lands on 4
    "broken-beat": Groove(
        "off-kilter and lively: kick and snare trade dotted 8ths, the snare lands on the and of 2 and on 4, broken hats",
        drums=({"kick": ((0, 1), (.75, .75), (2.25, .85)), "brush": ((1.5, .9), (3, 1), (3.5, .25)),
                "hat": ((0, 1), (.5, .7), (1, .8), (1.25, .4), (1.75, .7), (2.5, .8), (2.75, .4), (3.25, .7), (3.75, .5))},
               {"kick": ((0, 1), (.75, .75), (2.5, .85), (3.75, .45)), "brush": ((1.5, .9), (2.25, .25), (3, 1)),
                "hat": ((0, 1), (.5, .7), (1, .8), (1.25, .4), (1.75, .7), (2, .8), (2.75, .5), (3.25, .7), (3.5, .6))}),
        bass=(((0, .6, "root", 1), (.75, 1.3, "root", .8), (2.25, .6, "fifth", .8), (3, .7, "root", .7),
               (3.75, .25, "approach", .6)),
              ((0, .6, "root", 1), (.75, 1.0, "fifth", .75), (2.5, 1.1, "root", .85), (3.75, .25, "approach", .6))),
        chords=(((0, .6, .9), (1.5, .6, .75), (2.25, 1.6, .8)), ((0, 1.3, .9), (1.5, .9, .75), (3, .9, .7))),
        swing=.025),
    # air: a hand drum and a shaker around long chords
    "drumless": Groove(
        "no kick and no snare: a hand drum and a light off-beat shaker around long rolling chords and a slow bass",
        drums=({"maraca": ((.5, .7), (1.5, .8), (2.5, .7), (3.5, .8)), "conga": ((0, .7), (1.5, .55), (3, .65))},
               {"maraca": ((.5, .7), (1.5, .8), (2.5, .7), (3.25, .35), (3.5, .8)),
                "conga": ((0, .7), (2.5, .55), (3, .65), (3.5, .4))}),
        bass=(((0, 1.9, "root", .9), (2, 1.9, "fifth", .6)), ((0, 3.4, "root", .9), (3.5, .5, "approach", .55))),
        chords=(((0, 1.9, .85), (2, 1.9, .65)), ((0, 2.9, .85), (3, .95, .55))),
        swing=0.0),
}


class Instruments:
    def __init__(self, rng: np.random.Generator, sr: int = SR):
        self.rng, self.sr = rng, sr

    def _t(self, n):
        return np.arange(n) / self.sr

    def piano(self, m, dur, vel=1.0):
        f = mtof(m); n = int((dur + 0.35) * self.sr); t = self._t(n); s = np.zeros(n)
        for k in range(1, 9):
            fk = k * f * np.sqrt(1 + 0.0004 * k * k)
            if fk > 9000:
                break
            s += np.sin(2 * np.pi * fk * t + self.rng.random()) * k ** -1.6 * np.exp(-t * (0.55 + 0.35 * k))
        s += lp(self.rng.standard_normal(n), 900) * np.exp(-t * 60) * 0.05        # soft felt hammer
        env = np.minimum(1, t / 0.006) * np.clip((dur + 0.35 - t) / 0.35, 0, 1)
        return lp(s * env, 100 * round(22 + 6 * vel)) * vel

    def rhodes(self, m, dur, vel=1.0):
        f = mtof(m); n = int((dur + 0.3) * self.sr); t = self._t(n)
        s = (np.sin(2 * np.pi * f * t + 0.45 * np.sin(2 * np.pi * f * t) * np.exp(-t * 3))
             + 0.18 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 2.2))
        env = np.minimum(1, t / 0.008) * np.exp(-t * 0.8) * np.clip((dur + 0.3 - t) / 0.3, 0, 1)
        return s * env * (1 + 0.12 * np.sin(2 * np.pi * 4.2 * t)) * vel

    def nylon(self, m, dur, vel=1.0):
        """Karplus-Strong vectorized one period per step: soft thumb pluck, dark body."""
        f = mtof(m); p = max(2, int(self.sr / f)); n = int((dur + 0.6) * self.sr)
        blk = lp(self.rng.standard_normal(p), 2600); out = np.empty(((n // p) + 2) * p)
        for k in range(len(out) // p):
            out[k * p:(k + 1) * p] = blk
            blk = 0.9955 * 0.5 * (blk + np.roll(blk, -1))
        out = out[:n]; t = self._t(n)
        return bp(out, 90, 4200) * np.exp(-t * 1.4) * np.minimum(1, t / 0.003) * vel * 1.4

    def pad(self, m, dur, vel=1.0):
        f = mtof(m); n = int((dur + 0.9) * self.sr); t = self._t(n); s = np.zeros(n)
        for det in (-0.12, 0.0, 0.11):
            for k in range(1, 9):
                s += np.sin(2 * np.pi * k * f * 2 ** (det / 12) * t + self.rng.random() * 6) / k
        env = np.clip(t / 0.7, 0, 1) * np.clip((dur + 0.9 - t) / 0.9, 0, 1)
        return lp(s * env, 1100) * vel * 0.22

    def sub(self, m, dur):
        n = int(dur * self.sr); t = self._t(n)
        return ((np.sin(2 * np.pi * mtof(m) * t) + 0.12 * np.sin(4 * np.pi * mtof(m) * t))
                * np.minimum(1, t / 0.02) * np.clip((dur - t) / 0.12, 0, 1))

    def kick(self):
        n = int(.45 * self.sr); t = self._t(n); f = 46 + 55 * np.exp(-t * 32)
        return np.sin(2 * np.pi * np.cumsum(f) / self.sr) * np.exp(-t * 7.5)

    def brush(self):
        n = int(.38 * self.sr); t = self._t(n)
        return (bp(self.rng.standard_normal(n), 1400, 6500) * np.minimum(1, t / 0.012) * np.exp(-t * 9)
                + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.25)

    def rim(self):
        n = int(.08 * self.sr); t = self._t(n)
        return bp(self.rng.standard_normal(n), 1600, 3600) * np.exp(-t * 90) * 1.6

    def hat(self, g=1.0):
        n = int(.07 * self.sr); t = self._t(n)
        return lp(hp(self.rng.standard_normal(n), 7000), 10000) * np.exp(-t * 75) * g

    def maraca(self):
        n = int(.09 * self.sr); t = self._t(n)
        return bp(self.rng.standard_normal(n), 4500, 9500) * np.minimum(1, t / 0.018) * np.exp(-t * 48)

    def conga(self):
        """An open hand drum: a soft low conga."""
        n = int(.32 * self.sr); t = self._t(n); f = 172 + 45 * np.exp(-t * 45)
        return (np.sin(2 * np.pi * np.cumsum(f) / self.sr) * np.exp(-t * 15)
                + lp(self.rng.standard_normal(n), 1800) * np.exp(-t * 140) * 0.4) * np.minimum(1, t / 0.002)


class LofiGenre(Genre):
    name = "lofi"
    description = "lo-fi hip hop: dusty swung drums, warm keys, sub bass, vinyl crackle and tape wow"
    bpm = (60, 92)
    modes = ("minor", "dorian", "major", "mixolydian", "lydian", "phrygian")
    voices = {"piano": "felt piano", "rhodes": "rhodes electric piano", "nylon": "nylon guitar",
              "pad": "warm pad"}
    grooves = GROOVES
    lead_rate = 6
    plays_song = "everything: melody, harmony, form, comp, bass and drums"

    def instruments(self, rng, sr, sampled):
        return sampled or Instruments(rng, sr)

    def start(self, piece):
        if piece.style.drums == "soft":
            piece.state["kick_beats"] = (0, 2)
        else:
            piece.state["kick_beats"] = KICK_PATTERNS[int(piece.rng.integers(len(KICK_PATTERNS)))]

    def schedule(self, piece, p):
        s, ins = piece.style, piece.inst
        B, add, chord_fn = 60 / s.bpm, piece.add, getattr(ins, s.chords)
        groove = self.grooves.get(s.groove) if p.cue != "stinger" else None
        if p.song is not None and groove is None:
            groove = self._play_song(piece, p)
        else:
            chords, bass, drums = self._own_patterns() if groove is None else self._groove_patterns(groove)
            if "chords" in p.layers:
                chords(piece, p)
            if "bass" in p.layers:
                bass(piece, p)
            if "drums" in p.layers:
                drums(piece, p)

        def at(beat):   # the melody sits in the groove's swing too
            if groove is None:
                return beat if p.song is None else swung(beat, s.swing)
            return groove.at(beat, s.swing)

        # lead and counter-melody (the counter on the chord instrument, quieter and slower)
        if "lead" in p.layers:
            lead_fn = getattr(ins, s.lead)
            for n in p.melody:
                add(lead_fn(n.midi, n.length * B * 0.95, 0.9), at(n.beat) * B + 0.012 * piece.rng.random(), 0.15,
                    0.30 if s.lead == "pad" else 0.20)
        if "counter" in p.layers:
            for n in p.counter:
                add(chord_fn(n.midi, n.length * B * 0.95, 0.6), at(n.beat) * B + 0.03, -0.25, 0.08)

    def _own_patterns(self):
        """The rhythm of a style without a groove, and of a final chord."""
        return self._own_chords, self._own_bass, self._own_drums

    def _groove_patterns(self, groove):
        return (lambda piece, p: self._groove_chords(piece, p, groove), lambda piece, p: self._groove_bass(piece, p, groove),
                lambda piece, p: self._groove_drums(piece, p, groove))

    def _play_song(self, piece, p):
        """The rhythm a written song asks for; what it leaves out comes from the groove it names, or from the genre.
        Returns that groove, if any: the melody shares its swing."""
        s, ins, add, rng, song = piece.style, piece.inst, piece.add, piece.rng, p.song
        B, groove = 60 / s.bpm, self.grooves.get(song.groove)
        chords, bass, drums = self._own_patterns() if groove is None else self._groove_patterns(groove)

        def onset(beat):
            at = swung(beat, s.swing) if groove is None else groove.at(beat, s.swing)
            return max(0.0, at * B + rng.normal(0, HUMAN))

        if "chords" in p.layers:
            if song.comp:
                chord_fn, spread = getattr(ins, s.chords), 0.02 if song.strummed else 0.008
                for hit, notes in song_chords(p, lambda c: song_voicing(piece, c)):
                    t, g = onset(hit.beat), (0.12 if hit.voice is None else 0.17) * hit.velocity
                    for i, m in enumerate(notes):
                        pan = (i - 1.5) * 0.18 if hit.voice is None else (hit.voice - 1.5) * 0.16
                        add(chord_fn(m, hit.length * B * 0.98, 0.45 + 0.4 * hit.velocity), t + i * spread, pan, g)
            else:
                piece.center = 0.5 * piece.center + 0.5 * SONG_CENTER
                chords(piece, p)
        if "bass" in p.layers:
            if song.bass:
                for n, v in song.bass:
                    add(ins.sub(n.midi, n.length * B * 0.95), onset(n.beat) if n.beat else 0.0, 0, 0.30 * v)
            else:
                bass(piece, p)
        if "drums" in p.layers:
            if song.drums and groove is None:
                self._hit_drums(piece, p, ((SONG_DRUMS.get(v, v), b, x) for v, b, x in song.drums), lambda b, _: onset(b))
            else:
                drums(piece, p)
        return groove

    def _own_chords(self, piece, p):
        """Soft strum; a passing chord takes beats 3-4, otherwise a quieter re-hit there every other bar."""
        s, ins, add, e, k = piece.style, piece.inst, piece.add, p.energy, p.key_offset
        B = 60 / s.bpm; BAR = 4 * B
        chord_fn = getattr(ins, s.chords)
        vc = piece.voice([x + k for x in p.chord.tones]); piece.center = float(np.mean(vc))
        for i, m in enumerate(vc):
            add(chord_fn(m, (BAR * 0.98 if p.passing is None else 2 * B), 0.8), i * 0.022, (i - 1.5) * 0.18, 0.11)
        if p.passing is not None:
            vp = piece.voice([x + k for x in p.passing.tones]); piece.center = float(np.mean(vp))
            for i, m in enumerate(vp):
                add(chord_fn(m, 2 * B * 0.98, 0.7), 2 * B + i * 0.02, (i - 1.5) * 0.18, 0.09)
        elif p.bar % 2 == 1 and e > 0.3 and p.section != "breakdown":
            for i, m in enumerate(vc[1:]):
                add(chord_fn(m, BAR * 0.45, 0.5), 2 * B + i * 0.02, (i - 1) * 0.2, 0.04 + 0.04 * e)

    def _own_bass(self, piece, p):
        """Root, back-half note, approach into the next root."""
        B = 60 / piece.style.bpm
        for i, n in enumerate(p.bass):
            piece.add(piece.inst.sub(n.midi, n.length * B * (0.95 if i else 1.0)), n.beat * B, 0,
                      0.30 if i == 0 else 0.20)

    def _own_drums(self, piece, p):
        """Sparse at low energy, the style's full pattern from the middle up."""
        s, ins, add, e, bar = piece.style, piece.inst, piece.add, p.energy, p.bar
        B = 60 / s.bpm
        dg = 0.7 + 0.6 * e
        full = e >= 0.45
        for kb in (piece.state["kick_beats"] if full else (0,)):
            add(ins.kick(), kb * B, 0, (0.42 if kb == int(kb) else 0.30) * dg)
        if s.drums == "busy" and e >= 0.6:
            add(ins.kick(), 3.75 * B, 0, 0.16 * dg)
        for b in ((1, 3) if full else (3,)):
            add(ins.brush(), b * B + 0.01, 0.08, 0.20 * dg)
        if full and s.drums != "soft" and bar % 2:
            add(ins.rim(), 3 * B + 0.01, -0.1, 0.10 * dg)
        steps = 4 if s.drums == "busy" and e >= 0.6 else 2
        hat_g = {"soft": 0.03, "lofi": 0.05, "busy": 0.045}[s.drums] * (1.0 if full else 0.6)
        for b in range(4):
            for h in range(steps):
                off = h * B / steps + (B * s.swing * 2 / steps if h % 2 else 0)
                add(ins.hat(0.6 if h % 2 else 1.0), b * B + off, -0.3,
                    hat_g * dg * (0.8 + 0.4 * piece.rng.random()))

    @staticmethod
    def _onset(piece, groove, beat, voice):
        s = piece.style
        return max(0.0, groove.at(beat, s.swing, voice) * 60 / s.bpm + piece.rng.normal(0, HUMAN))

    @staticmethod
    def _played(p, groove, hits):
        """Ghost notes and ornaments only in the full sections."""
        return [h for h in hits if p.energy >= 0.45 or h[-1] >= groove.GHOST]

    def _groove_chords(self, piece, p, groove):
        """The passing chord takes over at beat 3, and what rang before it stops there."""
        s, ins, B = piece.style, piece.inst, 60 / piece.style.bpm
        chord_fn = getattr(ins, s.chords)
        comp = self._played(p, groove, groove.chords[p.section_bar % len(groove.chords)])
        if s.chords == "pad":   # too slow to comp: it holds each chord
            comp = [(0, 3.95, 0.85)]
        if p.passing is not None and all(beat < ANTICIPATION for beat, _, _ in comp):
            comp = [*comp, (2, 1.9, 0.75)]
        chord, vc = None, []
        for beat, length, v in comp:
            passing = p.passing is not None and beat >= ANTICIPATION
            if (wanted := p.passing if passing else p.chord) is not chord:
                chord = wanted
                vc = piece.voice([x + p.key_offset for x in chord.tones]); piece.center = float(np.mean(vc))
            length = min(length, 4 - beat if passing or p.passing is None else 2 - beat)
            t = self._onset(piece, groove, beat, "chords")
            for i, m in enumerate(vc):
                piece.add(chord_fn(m, length * B * 0.98, 0.45 + 0.4 * v), t + i * 0.018, (i - 1.5) * 0.18, 0.12 * v)

    def _groove_bass(self, piece, p, groove):
        """The groove's rhythm on the composer's notes; a held bass (a moment's pedal) stays held."""
        ins, add, B = piece.inst, piece.add, 60 / piece.style.bpm
        if p.bass[0].length >= 4:
            add(ins.sub(p.bass[0].midi, 4 * B), 0, 0, 0.30)
            return
        for beat, length, degree, v in self._played(p, groove, groove.bass[p.section_bar % len(groove.bass)]):
            passing = p.passing is not None and beat >= ANTICIPATION
            chord, root = (p.passing, p.bass[1].midi) if passing else (p.chord, p.bass[0].midi)
            m = root
            if degree == "fifth":
                m = root + chord.tones[2] - chord.tones[0]
            elif degree == "approach" and p.bass[-1].beat == 3.5:   # none when the next bar keeps the root
                m = p.bass[-1].midi
            if p.passing is not None and not passing:
                length = min(length, 2 - beat)
            add(ins.sub(m, length * B * 0.95), self._onset(piece, groove, beat, "bass") if beat else 0.0, 0, 0.30 * v)

    def _groove_drums(self, piece, p, groove):
        hits = ((voice, beat, v) for voice, bar in groove.drums[p.section_bar % len(groove.drums)].items()
                for beat, v in self._played(p, groove, bar))
        self._hit_drums(piece, p, hits, lambda beat, voice: self._onset(piece, groove, beat, voice))

    @staticmethod
    def _hit_drums(piece, p, hits, onset):
        ins, dg = piece.inst, 0.7 + 0.6 * p.energy
        for voice, beat, v in hits:
            if v < Groove.GHOST:
                v *= GHOST_GAIN[piece.style.drums]
            if v:
                gain, pan = DRUM_MIX[voice]
                sound = ins.hat(1.0 if v >= 0.7 else 0.6) if voice == "hat" else getattr(ins, voice)()
                piece.add(sound, onset(beat, voice), pan, gain * dg * v * piece.rng.uniform(0.9, 1.1))

    def master(self, s):
        return Master(space=s.space, reverb=0.08 + 0.22 * s.space, room=0.2 + 1.6 * s.space, vinyl=s.vinyl,
                      wow=1.0, tone=int(2800 * 5 ** s.brightness), drive=MASTER_GAIN)


GENRE = LofiGenre()
