"""Soft electronic pulse with restrained synth colours, not a club master."""
from .hiphop import HiphopGenre


class ChillElectronicGenre(HiphopGenre):
    name = "chill_electronic"
    description = ("chill electronic / chillout: soft electronic music with a gentle four-on-the-floor pulse, mellow synth "
                   "chords and airy melodies; clean and modern, without lofi's dusty keys and crackle, and with the beat "
                   "ambient lacks")
    bpm = (80, 110)
    synth = True
    voices = {"piano": "soft square synth", "rhodes": "FM keys", "nylon": "synth pluck", "pad": "airy string synth"}
    kicks = ((0, 1, 2, 3),)

    drum_gain = 1.4     # the pulse is heard over the bass, not under it
    bass_gain = 0.16
    tone_gain = 2.0


GENRE = ChillElectronicGenre()
