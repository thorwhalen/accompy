"""
Chord resolvers — convert chord symbols to MIDI note numbers.

Registered converters: ChordSequence -> NoteSequence

Multiple backends, each wrapping a different music theory library:
- pychord: lightweight, good coverage of standard chord types
- music21: comprehensive, heavyweight, handles edge cases well
- mingus: pure Python music theory, no C dependencies
- tonal: the existing accompy dependency (thorwhalen/tonal)

Each resolver is a function: chord_symbol (str) -> list[int] (MIDI notes), and reads what
its library reads. We also provide converters that operate on whole ChordSequences: they
give each library the symbol in its own spelling (:mod:`accompy.chord_spelling`), and leave
the beats of a no-chord symbol (``N.C.``) silent.
"""

from __future__ import annotations

from typing import Callable

from ._pychord_modifiers import modified_chord
from .chord_spelling import chord_spellings, is_no_chord
from .converters import ChordSequence, NoteSequence, converter

# Type alias: a single-chord resolver
ChordResolver = Callable[[str], list[int]]

#: The lowest note a bass is moved down to: the low E of a bass guitar.
_LOWEST_BASS = 28


# ---------------------------------------------------------------------------
# Individual chord resolvers (str -> list[int])
# ---------------------------------------------------------------------------


def resolve_with_pychord(symbol: str, *, root_octave: int = 3) -> list[int]:
    """Resolve a chord symbol to MIDI notes using pychord.

    A chart sounds the same with every version from 1.4. Before 1.6 pychord knew a table of chords
    only, and not the modifiers written after one of them (``C7(9,13)``, ``Cm9b5``).

    >>> resolve_with_pychord("Cmaj7")
    [48, 52, 55, 59]
    >>> resolve_with_pychord("Am")
    [57, 60, 64]
    >>> resolve_with_pychord("Dbm9b5/G")
    [55, 61, 64, 71, 75]
    """
    from pychord import Chord

    try:
        semitones = Chord(symbol).components(visible=False)
    except ValueError:
        semitones = modified_chord(symbol)
    # The octaves pychord writes in note names are not used: 1.4 and 1.5 have the Cb of
    # Abm an octave too low.
    octave = root_octave + 1 + (semitones[0] < 0)  # a bass below the root
    return [semitone + 12 * octave for semitone in semitones]


def resolve_with_music21(symbol: str, *, root_octave: int = 3) -> list[int]:
    """Resolve a chord symbol to MIDI notes using music21.

    Handles the widest range of chord types including altered chords. The bass is the
    first note and the lowest: music21 can leave the one after a slash above the chord.

    >>> resolve_with_music21("Cmaj7")
    [48, 52, 55, 59]
    >>> resolve_with_music21("D7b9/F")
    [41, 42, 45, 48, 50, 51]
    """
    from music21 import harmony

    cs = harmony.ChordSymbol(symbol)
    notes = [p.midi for p in cs.pitches]
    if not notes:
        return []
    bass = cs.bass().midi
    notes.remove(bass)
    while notes and bass >= min(notes):
        bass -= 12
    notes = [bass, *notes]
    while min(notes) < _LOWEST_BASS:
        notes = [n + 12 for n in notes]
    return notes


def resolve_with_mingus(symbol: str, *, root_octave: int = 3) -> list[int]:
    """Resolve a chord symbol to MIDI notes using mingus.

    >>> resolve_with_mingus("Cmaj7")
    [36, 40, 43, 47]
    """
    from mingus.core import chords as mingus_chords
    from mingus.containers import Note

    note_names = mingus_chords.from_shorthand(symbol)
    return [int(Note(name, root_octave)) for name in note_names]


def resolve_with_tonal(symbol: str, *, transpose: int = -12) -> list[int]:
    """Resolve a chord symbol to MIDI notes using the tonal package.

    This is accompy's existing default resolver.

    >>> resolve_with_tonal("Cmaj7")
    [48, 52, 55, 59]
    """
    from .chord_resolution import tonal_resolver

    return tonal_resolver(symbol, transpose=transpose)


# ---------------------------------------------------------------------------
# Whole-sequence converters: ChordSequence -> NoteSequence
# ---------------------------------------------------------------------------


#: Resolver name -> its function. The names are also the libraries' in ``chord_spelling``.
CHORD_RESOLVERS: dict[str, ChordResolver] = {
    "pychord": resolve_with_pychord,
    "music21": resolve_with_music21,
    "mingus": resolve_with_mingus,
    "tonal": resolve_with_tonal,
}
DFLT_RESOLVER = "pychord"


def _try_resolver(resolver: ChordResolver, symbol: str) -> list[int]:
    """The notes ``resolver`` reads in ``symbol``; ``[]`` when it cannot read it."""
    try:
        return list(resolver(symbol))
    except ImportError:  # a library that is not installed is no unknown chord
        raise
    except Exception:  # each library has its own errors for an unknown chord
        return []


def _fallback_notes(symbol: str) -> list[int]:
    """The triad played for a symbol nothing reads, an octave above the renderer's."""
    from .renderers.midi import fallback_chord_notes

    return [n + 12 for n in fallback_chord_notes(symbol)]


def resolve_chord(symbol: str, name: str = DFLT_RESOLVER) -> list[int]:
    """The MIDI notes of a chart's ``symbol``, read by the resolver called ``name``.

    The symbol may be in any chart's spelling. ``N.C.`` and its like give no notes; a
    symbol the library cannot read gives a simpler chord, or a triad on its root.

    >>> resolve_chord("C^7"), resolve_chord("Eh7"), resolve_chord("N.C.")
    ([48, 52, 55, 59], [52, 55, 58, 62], [])
    """
    if is_no_chord(symbol):
        return []
    resolver = CHORD_RESOLVERS[name]
    for spelling in chord_spellings(symbol, library=name):
        if notes := _try_resolver(resolver, spelling):
            return notes
    return _fallback_notes(symbol)


def _make_sequence_converter(name: str) -> Callable[[ChordSequence], NoteSequence]:
    """Factory: a ChordSequence converter from the resolver called ``name``."""

    def convert_sequence(cs: ChordSequence) -> NoteSequence:
        return NoteSequence(
            notes=[
                (resolve_chord(symbol, name), duration)
                for symbol, duration in cs.chords
            ],
            tempo=cs.tempo,
            time_signature=cs.time_signature,
        )

    convert_sequence.__name__ = name
    convert_sequence.__doc__ = f"Convert ChordSequence to NoteSequence using {name}."
    return convert_sequence


# Create the sequence-level converters
chordseq_to_noteseq_pychord = _make_sequence_converter("pychord")
chordseq_to_noteseq_music21 = _make_sequence_converter("music21")
chordseq_to_noteseq_mingus = _make_sequence_converter("mingus")
chordseq_to_noteseq_tonal = _make_sequence_converter("tonal")


# ---------------------------------------------------------------------------
# Register converters
# ---------------------------------------------------------------------------

converter.register(
    ChordSequence,
    NoteSequence,
    chordseq_to_noteseq_pychord,
    name="pychord",
    is_default=True,
)

converter.register(
    ChordSequence, NoteSequence, chordseq_to_noteseq_music21, name="music21"
)

converter.register(
    ChordSequence, NoteSequence, chordseq_to_noteseq_mingus, name="mingus"
)

converter.register(ChordSequence, NoteSequence, chordseq_to_noteseq_tonal, name="tonal")
