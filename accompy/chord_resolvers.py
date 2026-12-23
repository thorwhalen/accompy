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

from .chord_spelling import chord_spellings, is_no_chord
from .converters import ChordSequence, NoteSequence, converter

# Type alias: a single-chord resolver
ChordResolver = Callable[[str], list[int]]


# ---------------------------------------------------------------------------
# Individual chord resolvers (str -> list[int])
# ---------------------------------------------------------------------------


def resolve_with_pychord(symbol: str, *, root_octave: int = 3) -> list[int]:
    """Resolve a chord symbol to MIDI notes using pychord.

    >>> resolve_with_pychord("Cmaj7")
    [48, 52, 55, 59]
    >>> resolve_with_pychord("Am")
    [57, 60, 64]
    """
    from pychord import Chord

    c = Chord(symbol)
    note_names = c.components_with_pitch(root_pitch=root_octave)
    return [_name_to_midi(n) for n in note_names]


def resolve_with_music21(symbol: str, *, root_octave: int = 3) -> list[int]:
    """Resolve a chord symbol to MIDI notes using music21.

    Handles the widest range of chord types including altered chords.

    >>> resolve_with_music21("Cmaj7")
    [48, 52, 55, 59]
    """
    from music21 import harmony

    cs = harmony.ChordSymbol(symbol)
    return [p.midi for p in cs.pitches]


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
# Helper: note name -> MIDI number
# ---------------------------------------------------------------------------

_NOTE_MAP = {
    "C": 0,
    "D": 2,
    "E": 4,
    "F": 5,
    "G": 7,
    "A": 9,
    "B": 11,
}


def _name_to_midi(name: str) -> int:
    """Convert a note name like 'C#3' or 'Eb4' to MIDI number.

    >>> _name_to_midi('C4')
    60
    >>> _name_to_midi('A3')
    57
    >>> _name_to_midi('Bb3')
    58
    """
    # Parse: letter + optional accidental + octave
    letter = name[0].upper()
    rest = name[1:]

    accidental = 0
    while rest and rest[0] in ("#", "b"):
        if rest[0] == "#":
            accidental += 1
        else:
            accidental -= 1
        rest = rest[1:]

    octave = int(rest) if rest else 4
    return _NOTE_MAP[letter] + accidental + (octave + 1) * 12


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


def _tonal_unaided(symbol: str) -> list[int]:
    """What tonal reads by itself: ``Do7`` as solfege do (C) + 7, not as D diminished."""
    from tonal.chords import chord_to_notes

    return [n - 12 for n in chord_to_notes(symbol)]


def reads_as_written(symbol: str, name: str = DFLT_RESOLVER) -> bool:
    """Whether the library plays ``symbol`` the same with no respelling.

    >>> reads_as_written("Cmaj7"), reads_as_written("C^7"), reads_as_written("N.C.")
    (True, False, False)
    """
    reader = _tonal_unaided if name == "tonal" else CHORD_RESOLVERS[name]
    as_written = _try_resolver(reader, symbol)
    return (as_written or _fallback_notes(symbol)) == resolve_chord(symbol, name)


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
