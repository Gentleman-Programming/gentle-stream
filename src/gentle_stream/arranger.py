"""Plays a written score (`song.Song`) through the composer's interface, musical whatever the score says.

`SongComposer` answers the same `BarPlan`s as the shared composer: every genre plays the song's form, harmony and melody
through the fields it already reads, with its own drums and bass. The genres that also play the song's own rhythm read
it from `BarPlan.song`: how the chords are played, the bass figure and the drum pattern.

The score is adapted to the harmony as it sounds: strong and long notes sit on the chord or on a tension it bears, a note
held into the next chord is cut where it would clash, wide leaps are folded, crowded bars are thinned to what the genre
bears, every phrase ends with room to breathe and every section on a note at rest. What a part does not say comes from
the shared composer: its melody, its bass line, the genre's drums. The notes of the first time through the form depend
on the score alone, not on the seed; later cycles vary it (a dropped layer, an octave, ornaments, a counter-melody).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .composer import BarPlan, Chord, Composer, Note, _Bar
from .song import LAYERS, Part, SongChord
from .style import Style

CENTRES = {"low": 67, "mid": 72, "high": 76}   # where a phrase sits, by register
LEAD_RANGE = (58, 86)
BASS_RANGE = (28, 50)
FULL_ENERGY = 0.45      # under it ghost notes rest, as in the grooves
VELOCITY = {"X": 1.0, "x": 0.8, "o": 0.35}
HITS = 10               # chord hits per bar
ARPS = {"up": (0, 1, 2, 3), "down": (3, 2, 1, 0), "broken": (0, 2, 1, 3)}
COMPS = {"block": ((0, 1.0), (2.5, .6)), "strum": ((0, 1.0), (1.5, .6), (2, .8), (3.5, .55)), "pad": ((0, .85),),
         "stabs": ((.5, .8), (1.5, .7), (2.5, .8), (3.5, .7))}
COLOUR_STEPS = {"": (0, 2, 4), "7": (0, 2, 4, 6), "9": (0, 2, 4, 6, 8), "add9": (0, 2, 4, 8), "sus": (0, 3, 4),
                "dom": (0, 2, 4, 6)}


@dataclass(frozen=True)
class Hit:
    """The chords played once: the whole chord, or one voice of it (an index from the lowest) in an arpeggio."""
    beat: float
    length: float
    velocity: float
    voice: int | None = None


@dataclass(frozen=True)
class SongBar:
    """What a written song adds to a bar, for the genres that play it. An empty field: the genre's own way."""
    comp: tuple[Hit, ...]
    strummed: bool
    bass: tuple[tuple[Note, float], ...]               # (note, velocity)
    drums: tuple[tuple[str, float, float], ...]        # (voice, beat, velocity)
    groove: str
    omit: tuple[frozenset[int], frozenset[int]]        # pitch classes the lead leaves no room for, per half bar

    def clear(self, voicing: list[int], beat: float) -> list[int]:
        """`voicing` without the voices a semitone away from the melody."""
        return [m for m in voicing if m % 12 not in self.omit[beat >= 2]] or voicing


def swung(beat: float, swing: float) -> float:
    """Where a beat of a written pattern falls: `swing` (`Style.swing`) delays the off-beats up to a triplet, and the
    16ths follow; triplets stay."""
    if abs(beat * 4 - round(beat * 4)) > 1e-3:
        return beat
    whole, part = divmod(beat, 1)
    late = 0.5 + 0.55 * swing
    return whole + (part * late / 0.5 if part < 0.5 else late + (part - 0.5) * (1 - late) / 0.5)


# ---------------------------------------------------------------- the phrase
def phrase(part: Part, lead_rate: int) -> tuple[list[list], int]:
    """The part's melody as [onset, step, length] and its bars: folded leaps, thinned bars, room to breathe."""
    notes, at, last = [], 0.0, None
    for step, beats in part.melody:
        if step is not None:
            while last is not None and step - last > 7:
                step -= 7
            while last is not None and last - step > 7:
                step += 7
            notes.append([at, step, beats]); last = step
        at += beats
    bars = max(1, int(np.ceil(at / 4 - 1e-6)))
    # crowded: the shortest notes on the weakest beats give their time to the note before them
    for bar in range(bars):
        while len(inside := [n for n in notes if bar * 4 <= n[0] < bar * 4 + 4]) > lead_rate:
            weak = min((n for n in inside if n is not notes[0]), key=lambda n: (_weight(n[0]), n[2], -n[0]))
            _absorb(notes, weak)
    run = 0
    for n in list(notes):                                # no endless run of short notes
        run = run + 1 if n[2] <= 0.5 else 0
        if run > 6 and _weight(n[0]) < 2:
            _absorb(notes, n)
            run = 0
    need = min(2.0, 4 * bars / 8)                        # an eighth of the phrase is silence
    if 4 * bars - sum(n[2] for n in notes) < need:
        end = 4 * bars - need
        notes = [n for n in notes if n[0] < end - 0.2]
        notes[-1][2] = min(notes[-1][2], end - notes[-1][0])
    return notes, bars


def _weight(beat: float) -> int:
    """3 on beats 1 and 3, 2 on the others, 1 on their halves, 0 elsewhere."""
    return 3 if beat % 2 == 0 else 2 if beat % 1 == 0 else 1 if beat % 0.5 == 0 else 0


def _absorb(notes: list[list], note: list) -> None:
    i = next(i for i, n in enumerate(notes) if n is note)
    if abs(notes[i - 1][0] + notes[i - 1][2] - note[0]) < 0.3:
        notes[i - 1][2] = note[0] + note[2] - notes[i - 1][0]
    del notes[i]


class SongComposer(Composer):
    def __init__(self, style: Style, seed: int, ton: int, chord_hook=None, lead_rate: int = 8):
        super().__init__(style, seed, ton, chord_hook)
        self.song = style.song
        self.phrases = {p.name: phrase(p, lead_rate) for p in self.song.parts if p.melody}
        self._layers: list[frozenset[str]] = []      # per bar
        self._parts: list[Part] = []
        self._lengths: list[int] = []                # per bar: the bars of its section
        self._chords: list[SongChord] = []           # per half bar, as written

    # ------------------------------------------------------------ public
    def plan(self, bar: int) -> BarPlan:
        p = super().plan(bar)
        layers = frozenset(x for x in p.layers if x in self._layers[bar] or x == "counter")
        return replace(p, layers=layers, song=self._rhythm(bar, layers), bars=self._lengths[bar],
                       following=self._bars[self._next_section(bar)].section)

    def _next_section(self, bar: int) -> int:
        """The first bar of the section after the one `bar` is in."""
        start = bar + self._lengths[bar] - self._bars[bar].section_bar
        while len(self._bars) <= start:
            self._plan_cycle()
        return start

    # ------------------------------------------------------------ form
    def _roles(self) -> list[str]:
        """The sections under the names the genres know, from their place, energy and layers."""
        form, out = self.song.form, []
        full = [s.energy for s in form if "d" in s.layers] or [0.0]
        loud = max(0.5, (min(full) + max(full)) / 2)
        for i, s in enumerate(form):
            if i and i == len(form) - 1:
                role = "release"
            elif i == 0 and ("d" not in s.layers or s.energy < 0.35):
                role = "intro"
            elif "d" not in s.layers and s.energy < 0.5:
                role = "breakdown"
            else:
                role = "B" if s.energy >= loud and s.energy > min(full) else "A"
                role += "'" if role in out else ""
            out.append(role)
        return out

    def _plan_cycle(self) -> None:
        sections = list(zip(self.song.form, self._roles()))
        if self.cycle and sections[0][1] == "intro" and len(sections) > 3:
            del sections[0]                          # an intro opens the song once, like the shared form's
        for i, (section, role) in enumerate(sections):
            twist = ("", "octave", "ornaments", "thin", "counter")[int(self.rng.integers(5))] if self.cycle else ""
            self._section(section, role, i == len(sections) - 1, twist)
        self.cycle += 1

    def _section(self, s, role: str, final: bool, twist: str) -> None:
        part, n, start = self.song.part(s.part), s.bars, len(self._bars)
        line = part.chords or tuple(SongChord(d, "7", 1, 4) for d in self.style.progression)
        halves = [c for c in line for _ in range(c.beats // 2)]
        halves = [halves[i % len(halves)] for i in range(2 * n)]
        if final and halves[-1].degree != 1:         # the song closes on its tonic
            halves[-2:] = [next((c for c in line if c.degree == 1), SongChord(1, "", 1, 4))] * 2
        self._chords += halves
        energy = float(min(1.0, s.energy * (0.6 + 0.8 * self.style.energy)))
        for i in range(n):
            a, b = halves[2 * i], halves[2 * i + 1]
            same = (a.degree, a.colour, a.bass) == (b.degree, b.colour, b.bass)
            layers = {LAYERS[x] for x in s.layers}
            if twist == "thin" and i < n // 2 and n >= 4:
                layers -= {"drums"} if energy < 0.7 else {"bass"}
            self._bars.append(_Bar(role, i, energy, self._written(a), None if same else self._written(b),
                                   approach=float(self.rng.random()), drums="drums" in layers))
            self._layers.append(frozenset(layers))
            self._parts.append(part)
            self._lengths.append(n)
        if "l" not in s.layers or self.style.lead == "none":
            return
        if part.name in self.phrases:
            self._sing(start, n, part, twist)
        else:                                        # no melody in the score: the shared composer's
            for pos in range(0, n - 3, 8):
                self._melody(start + pos, role if role in ("A", "B", "A'", "B'") else "A", 8 if n - pos >= 8 else 4, 0)
        if twist == "counter":
            self._counter(start, n, 0)

    # ------------------------------------------------------------ harmony
    def _written(self, c: SongChord) -> Chord:
        """The chord of the key, without the ninths, fourths and fifths that would grate."""
        sc, d = self.scale_iv, c.degree - 1

        def above(k):
            return sc[(d + k) % 7] + 12 * ((d + k) // 7) - sc[d]

        steps = COLOUR_STEPS[c.colour]
        iv = [above(k) for k in steps]
        if c.colour == "dom":
            iv = [0, 4, 7, 10]
        elif c.colour == "sus" and (iv[1] != 5 or iv[2] != 7):
            iv = [above(k) for k in (0, 2, 4)]
        elif c.colour in ("9", "add9") and (iv[-1] != 14 or iv[2] != 7):
            iv.pop()
        if len(iv) == 3:                             # a triad is doubled at the octave: genres expect four tones
            iv.append(12)
        return self._hooked(Chord(c.degree, tuple(sc[d] + x for x in iv)))

    def _at(self, start: int, beat: float) -> Chord:
        """The chord sounding `beat` beats after bar `start`."""
        b = self._bars[start + int(beat // 4)]
        return b.passing if b.passing is not None and beat % 4 >= 2 else b.chord

    def _sits(self, chord: Chord) -> set[int]:
        """Pitch classes that may rest on `chord`: its tones, and the tensions of the key it bears."""
        root = chord.tones[0]
        iv = {(t - root) % 12 for t in chord.tones}
        tensions = {2} if 7 in iv else set()
        if 10 not in iv or 4 not in iv:              # a dominant only takes its ninth
            tensions |= {9, 11} if 4 in iv else {5, 10} if 3 in iv else set()
        key = {o % 12 for o in self.scale_iv}
        iv |= {t for t in tensions if (root + t) % 12 in key}
        return {(self.ton + root + t) % 12 for t in iv}

    # ------------------------------------------------------------ melody
    def _pitch(self, step: int) -> int:
        octave, degree = divmod(step - 1, 7)
        return self.ton + 24 + 12 * octave + self.scale_iv[degree]

    def _sing(self, start: int, n: int, part: Part, twist: str) -> None:
        line, bars = self.phrases[part.name]
        mean = float(np.average([self._pitch(s) for _, s, _ in line], weights=[ln for *_, ln in line]))
        lift = 12 * round((CENTRES[part.register] - mean) / 12)
        if twist == "octave":
            lift += 12 if mean + lift + 12 <= 80 else -12
        out: list[list] = []
        up = 2 if mean + lift < 70 else -2
        for r, first in enumerate(range(0, n, bars)):
            if self.style.lead_density < 0.34 and r % 2:      # a sparse melody answers itself with silence
                continue
            # a phrase said more than twice moves on: sequenced, then silent, then upside down
            form = "" if n <= 2 * bars or first + bars >= n else ("", "", "turn", "", "rest", "mirror", "turn", "")[r % 8]
            if form == "rest":
                continue
            turn = up if form == "turn" else 0
            for onset, step, length in line:
                step = 2 * line[0][1] - step if form == "mirror" else step
                at = 4 * first + onset
                if at < 4 * n:
                    out.append([at, self._pitch(step + turn) + lift, min(length, 6, 4 * n - at)])
        while len(out) > 1 and out[-1][0] > 4 * n - 1:        # a section never ends on a note cut short
            out.pop()
        last = None
        for note, following in zip(out, [*out[1:], None]):
            last = self._fit(start, note, last, following)
        self._close(start, n, out)
        if twist == "ornaments":
            out = self._ornament(out)
        for i in range(n):
            bar = self._bars[start + i]
            bar.melody = tuple(Note(at - 4 * i, m, ln) for at, m, ln in out if 4 * i <= at < 4 * i + 4)
            bar.lead = bool(bar.melody)

    def _fit(self, start: int, note: list, last: int | None, following_note: list | None) -> int:
        """Move `note` onto the harmony it sounds over; cut it where it would clash with the next chord. A short note
        that leans on a chord tone and falls into it by step stays as written."""
        at, m, length = note
        while m > LEAD_RANGE[1]:
            m -= 12
        while m < LEAD_RANGE[0]:
            m += 12
        chord, change = self._at(start, at), None
        for beat in np.arange(2 * (at // 2) + 2, at + length - 1e-6, 2):
            if self._at(start, float(beat)) != chord:
                change = float(beat)
                break
        sits = self._sits(chord)
        if change is not None:
            before, after, following = change - at, at + length - change, self._sits(self._at(start, change))
            if after > before:                       # an anticipation belongs to the chord it is held into
                sits = (sits & following or following) if before > 0.5 else following
            elif m % 12 not in following:
                length = before
        strong = at % 2 == 0 or length >= 1 or int(at // 2) != int((at + length - 1e-6) // 2)
        leans = (length < 1 and following_note is not None and following_note[0] - at < 1 and following_note[1] % 12 in sits
                 and 0 < abs(following_note[1] - note[1]) <= 2)
        if strong and not leans and m % 12 not in sits:
            near = [m + d for d in (-1, 1, -2, 2, -3, 3) if (m + d) % 12 in sits]
            m = next((x for x in near if x != last), near[0] if near else m)
        elif not strong:                             # under a borrowed dominant the scale takes its leading tone
            tones = {(self.ton + t) % 12 for t in chord.tones}
            if m % 12 not in tones and (m + 1) % 12 in tones and chord.degree \
                    and chord.tones[1] - chord.tones[0] == 4 and (chord.tones[1] % 12) not in self.scale_iv \
                    and (m + 1 - self.ton - chord.tones[1]) % 12 == 0:
                m += 1
        note[1], note[2] = m, length
        return m

    def _close(self, start: int, n: int, out: list[list]) -> None:
        """The section's last note rests on the tonic when the chord holds it, else on the chord."""
        at, m, length = out[-1]
        triad = {(self.ton + t) % 12 for t in self._at(start, at).tones[:3]}
        tonic = self.ton % 12
        out[-1] = [at, self._nearest(m, {tonic} if tonic in triad else triad),
                   max(length, min(2.0 - at % 2, 4 * n - at))]

    def _ornament(self, notes: list[list]) -> list[list]:
        """Long notes turn to their upper neighbour before they end."""
        scale, out = self._scale(0), []
        for at, m, length in notes:
            if length >= 1.5 and (at + length - 0.5) % 2 and m in scale[:-1] and self.rng.random() < 0.6:
                out += [[at, m, length - 0.5], [at + length - 0.5, scale[scale.index(m) + 1], 0.5]]
            else:
                out.append([at, m, length])
        return out

    # ------------------------------------------------------------ rhythm
    def _rhythm(self, bar: int, layers: frozenset[str]) -> SongBar:
        b, part = self._bars[bar], self._parts[bar]
        return SongBar(self._comp(b, part), part.comp in ("strum", "block"),
                       self._figure(bar, part), self._pattern(bar, part), part.groove, self._omit(bar, layers))

    def _comp(self, b: _Bar, part: Part) -> tuple[Hit, ...]:
        if not part.comp:
            return ()
        arp = ARPS.get(part.comp)
        if part.hits:
            size = len(part.hits) // 2 if len(part.hits) >= 24 else len(part.hits)
            first = size * (b.section_bar % 2) if len(part.hits) >= 24 else 0
            hits = [(4 * i / size, VELOCITY[x]) for i, x in enumerate(part.hits[first:first + size]) if x != "."]
        elif arp:
            hits = [(i / 2, 0.8 if i % 2 == 0 else 0.6) for i in range(8) if b.energy >= 0.35 or i % 2 == 0]
        else:
            hits = [h for h in COMPS[part.comp] if b.energy >= 0.35 or h[1] >= 0.8]
        while len(hits) > (16 if arp else HITS):
            hits.remove(min(hits, key=lambda h: (_weight(h[0]), h[1], -h[0])))
        changes = [0.0] + ([2.0] if b.passing is not None else [])
        for at in changes:                           # every chord is heard, at most half a beat late
            if not any(at <= beat <= at + 0.5 for beat, _ in hits):
                hits.append((at, 0.75))
        hits.sort()
        out, voice = [], 0
        for i, (beat, velocity) in enumerate(hits):
            end = min([x for x in (*changes, 4.0) if x > beat])
            following = hits[i + 1][0] if i + 1 < len(hits) else 4.0
            length = min(0.4, end - beat) if part.comp == "stabs" else min(2.0 if arp else following - beat, end - beat)
            voice = 0 if beat in changes else voice
            out.append(Hit(beat, length, velocity, arp[voice % 4] if arp else None))
            voice += 1
        return tuple(out)

    def _pattern(self, bar: int, part: Part) -> tuple[tuple[str, float, float], ...]:
        """The drum pattern in this bar; a section's last bar leads into the next one on the snare."""
        b, out = self._bars[bar], []
        for voice, grid in part.drums:
            size, first = (len(grid) // 2, b.section_bar % 2) if len(grid) >= 24 else (len(grid), 0)
            hits = [(4 * i / size, VELOCITY[x]) for i, x in enumerate(grid[size * first:size * (first + 1)]) if x != "."]
            hits = [h for h in hits if b.energy >= FULL_ENERGY or h[1] >= 0.5]
            most = 16 if voice in ("hat", "shaker") else 6
            while len(hits) > most:
                hits.remove(min(hits, key=lambda h: (_weight(h[0]), h[1], -h[0])))
            out += [(voice, *h) for h in hits]
        snare = next((v for v, _ in part.drums if v in ("snare", "rim")), None)
        if snare and b.energy >= FULL_ENERGY and self._lengths[bar] >= 4 and b.section_bar == self._lengths[bar] - 1:
            taken = {beat for v, beat, _ in out if v == snare}
            out += [(snare, beat, v) for beat, v in ((3.5, 0.45), (3.75, 0.6)) if beat not in taken]
        return tuple(out)

    # ------------------------------------------------------------ bass
    def _tone(self, chord: Chord, symbol: str) -> int:
        root = self._bass_midi(chord, 0)
        iv = [t - chord.tones[0] for t in chord.tones]
        up = {"1": 0, "3": iv[1], "5": iv[2], "7": iv[3] if len(iv) > 3 and iv[3] in (9, 10, 11) else iv[2],
              "8": 12}[symbol]
        return root + up if root + up <= BASS_RANGE[1] else root + up - 12

    def _figure(self, bar: int, part: Part) -> tuple[tuple[Note, float], ...]:
        """The bass figure on this bar's chords: a root (or the written bass) on every change, nothing held into it."""
        if not part.bass:
            return ()
        b, size = self._bars[bar], 4 * int(np.ceil(sum(x for _, x in part.bass) / 4 - 1e-6))
        offset, at, notes = 4 * b.section_bar % size, 0.0, []
        changes = [0.0] + ([2.0] if b.passing is not None else [])
        for symbol, beats in part.bass:
            beat = at - offset
            at += beats
            if symbol == "r" or not 0 <= beat < 4:
                continue
            end = min(beat + beats, *(x for x in (*changes, 4.0) if x > beat), 4.0)
            notes.append([beat, symbol, end - beat])
        for i, change in enumerate(changes):
            until = changes[i + 1] if i + 1 < len(changes) else 4.0
            first = next((n for n in notes if change <= n[0] < until), None)
            if first is None or first[0] > change + 0.5:
                notes.append([change, "1", min(1.5, (first[0] if first else until) - change)])
            elif first[1] != "8" and (change or not b.section_bar or self._bars[bar - 1].chord != b.chord):
                first[1] = "1"
        out = []
        for i, (beat, symbol, length) in enumerate(sorted(notes)):
            chord, half = self._at(bar, beat), 2 * bar + (beat >= 2)
            if symbol == "a":
                m = self._approach(chord, self._at(bar, 2.0) if beat < 2 else self._bars[bar + 1].chord)
            else:
                written = self._chords[half].bass
                m = self._tone(chord, str(written) if symbol == "1" and beat - 2 * (beat >= 2) <= 0.5 else symbol)
            out.append((Note(beat, m, length), 1.0 if i == 0 else 0.65 if symbol == "a" else 0.8))
        return tuple(out)

    def _approach(self, chord: Chord, following: Chord) -> int:
        root, target = self._bass_midi(chord, 0), self._bass_midi(following, 0)
        if target % 12 == root % 12:
            return self._tone(chord, "5")
        key = {(self.ton + o) % 12 for o in self.scale_iv}
        steps = [target + d for d in (-1, 1, -2, 2) if (target + d) % 12 in key and (target + d) != root]
        return min(steps or [target - 1], key=lambda m: abs(m - root))

    # ------------------------------------------------------------ room for the lead
    def _omit(self, bar: int, layers: frozenset[str]) -> tuple[frozenset[int], frozenset[int]]:
        out = []
        for half in (0, 2):
            chord = self._at(bar, half)
            tones = {(self.ton + t) % 12 for t in chord.tones} - {(self.ton + chord.tones[1]) % 12}
            lead = [n for n in self._bars[bar].melody if n.length >= 0.75 and n.beat < half + 2
                    and n.beat + n.length > half] if "lead" in layers else []
            out.append(frozenset((n.midi + d) % 12 for n in lead for d in (-1, 1)) & tones)
        return out[0], out[1]
