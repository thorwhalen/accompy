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

import re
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

    Every version of pychord gives the same notes. Before 1.6 it knew a table of chords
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
        semitones = _modified_chord(symbol)
    # The octaves pychord writes in note names are not used: 1.4 and 1.5 have the Cb of
    # Abm an octave too low.
    octave = root_octave + 1 + (semitones[0] < 0)  # a bass below the root
    return [semitone + 12 * octave for semitone in semitones]


_PYCHORD_CHORD = re.compile(
    r"(?P<root>[A-G](?:b{1,2}|#{1,2})?)(?P<quality>.*?)(?:/(?P<bass>[A-G](?:b{0,2}|#{0,2})))?"
)
_ALTERED = r"[b#](?:5|9|11|13)"
_WORD = r"add[b#]?(?:2|4|6|9|11|13)|(?:no|omit)\d+"
#: A modifier written after a chord: ``(b9,#11)``, ``add9``, ``no5``, ``b5``.
_MODIFIER = re.compile(rf"\((?P<group>[^()]*)\)|{_WORD}|{_ALTERED}")
_IN_A_GROUP = re.compile(rf"{_WORD}|{_ALTERED}|9|11|13")


def _modified_chord(symbol: str) -> list[int]:
    """The semitones above C of a chord of pychord's table with modifiers after its name,
    as pychord 1.6 reads it; a ValueError when it is not one.

    >>> _modified_chord("C7(9,13)"), _modified_chord("Am9b5/G")
    ([0, 4, 7, 10, 14, 21], [7, 9, 12, 15, 23])
    """
    from pychord import QualityManager
    from pychord.utils import note_to_val

    if not (match := _PYCHORD_CHORD.fullmatch(symbol)):
        raise ValueError(f"Not a chord: {symbol}")
    table = {
        name: quality.intervals
        for name, quality in QualityManager().get_qualities().items()
    }
    if not (splits := _splits(match["quality"], table)):
        raise ValueError(f"Unknown quality: {match['quality']}")
    # A name that is itself a shorter one with modifiers (13b9) is read as that: the #9 of
    # 13b9#9 is added to its b9, and does not replace it.
    name, modifiers = next(
        (name, modifiers)
        for name, modifiers in splits
        if not any(
            set(_modified(table[shorter], own)) == set(table[name])
            for shorter, own in _splits(name, table)
        )
    )
    root = note_to_val(match["root"])
    intervals = _modified(table[name], modifiers)
    semitones = sorted(root + _interval_semitones(i) for i in intervals)
    if match["bass"]:
        bass = note_to_val(match["bass"])
        semitones = [s for s in semitones if (s - bass) % 12]
        semitones.insert(0, bass - 12 if bass > semitones[0] else bass)
    return semitones


def _splits(quality: str, names) -> list[tuple[str, list[str]]]:
    """The ways to read ``quality`` as one of ``names`` and modifiers, longest name first.

    >>> _splits("7b9(13)", {"", "7", "7b9"})
    [('7b9', ['13']), ('7', ['b9', '13'])]
    """
    ends = reversed(range(len(quality)))
    splits = [
        (quality[:end], _read_modifiers(quality[end:], after_a_name=end > 0))
        for end in ends
        if quality[:end] in names
    ]
    return [(name, modifiers) for name, modifiers in splits if modifiers]


def _read_modifiers(text: str, *, after_a_name: bool) -> list[str] | None:
    """The modifiers that make up ``text``, or None if anything else is in it.

    >>> _read_modifiers("(b9, 13)add11", after_a_name=False)
    ['b9', '13', 'add11']
    """
    modifiers, at = [], 0
    while at < len(text):
        if not (match := _MODIFIER.match(text, at)):
            return None
        if match["group"] is not None:
            group = [part.strip() for part in match["group"].split(",")]
            if not all(map(_IN_A_GROUP.fullmatch, group)):
                return None
            modifiers += group
        elif match[0][0] in "b#" and not after_a_name:  # Cb5 is a chord on Cb
            return None
        else:
            modifiers.append(match[0])
        at = match.end()
    return modifiers


def _modified(intervals: list[str], modifiers: list[str]) -> list[str]:
    """``intervals`` (``b7``) with what is altered replaced, then added, then left out."""
    omitted = [re.sub(r"\D", "", m) for m in modifiers if m.startswith(("no", "omit"))]
    others = [m for m in modifiers if not m.startswith(("no", "omit"))]
    altered = {m.lstrip("b#") for m in others if m[0] in "b#"}
    result = [i for i in intervals if i.lstrip("b#") not in altered]
    result += [m.removeprefix("add") for m in others]
    for degree in omitted:
        if degree == "1" or degree not in {i.lstrip("b#") for i in result}:
            raise ValueError(f"No degree {degree} to leave out")
        result = [i for i in result if i.lstrip("b#") != degree]
    if len(result) < 2:
        raise ValueError("A chord has two notes or more")
    return list(dict.fromkeys(result))


def _interval_semitones(interval: str) -> int:
    """The semitones of an interval in pychord's names.

    >>> [_interval_semitones(i) for i in ("1", "b3", "bb7", "#11")]
    [0, 3, 9, 18]
    """
    octaves, step = divmod(int(interval.lstrip("b#")) - 1, 7)
    natural = 12 * octaves + (0, 2, 4, 5, 7, 9, 11)[step]
    return natural + interval.count("#") - interval.count("b")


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
