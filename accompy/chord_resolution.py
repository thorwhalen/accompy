"""
Chord symbol to MIDI notes resolution.

Provides pluggable chord resolution with multiple backends (tonal, music21).
Implements dependency injection pattern for flexibility.
"""

from __future__ import annotations

import re
from typing import Callable

from .chord_spelling import chord_spellings

# Type alias for chord resolvers
# A ChordResolver takes a chord symbol and returns a list of MIDI note numbers
ChordResolver = Callable[[str], list[int]]

# Default transpose setting (tonal library anchors to C4=60, we prefer C3=48)
DFLT_CHORD_TRANSPOSE_SEMITONES = -12


def tonal_resolver(
    symbol: str, *, transpose: int = DFLT_CHORD_TRANSPOSE_SEMITONES
) -> list[int]:
    """
    Resolve chord symbol to MIDI notes using the tonal package (default).

    The tonal package is lightweight and designed for music theory operations.
    It anchors chord roots around C4=60. We apply a default -12 semitone transpose
    to voice chords closer to C3=48 for better bass/piano range.

    A symbol may be in any chart's spelling (see :mod:`accompy.chord_spelling`): what
    tonal does not know plays as a simpler chord of the same family. A symbol with no
    readable root is a ValueError.

    Args:
        symbol: Chord symbol (e.g., "Dm7", "G7", "Cmaj7")
        transpose: Semitone offset to apply (default: -12)

    Returns:
        List of MIDI note numbers

    Example:
        >>> notes = tonal_resolver("Cmaj7")
        >>> len(notes) > 0
        True
        >>> tonal_resolver("CMI7") == tonal_resolver("C-7")
        True

    Note:
        Requires: pip install tonal
        See: https://github.com/thorwhalen/tonal
    """
    from tonal.chords import chord_to_notes

    for spelling in chord_spellings(symbol, library="tonal"):
        if notes := _letter_root_notes(spelling):
            break
    else:  # a solfege or a lower-case root
        notes = list(chord_to_notes(symbol))
    if transpose:
        notes = [n + transpose for n in notes]
    return notes


_LETTER_ROOT = re.compile(r"([A-G][#b]?)(.*)", re.DOTALL)


def _letter_root_notes(symbol: str):
    """``symbol``'s notes read with a letter-name root (``D`` + ``o7``), else None.

    tonal also knows solfege names, and ``Do7b9`` is C (``do``) with a flat ninth to it,
    where accompy reads D diminished 7 (``o7``); before 0.0.29 it read ``Do7`` that way
    too, and not ``Fadd9``. A chart symbol starting with an upper-case letter name is read
    with that letter as its root whenever the rest is a quality tonal knows.

    >>> _letter_root_notes("Do7"), _letter_root_notes("Fadd9"), _letter_root_notes("sol7")
    ([62, 65, 68, 71], [65, 69, 72, 79], None)
    """
    from tonal.chords import _simplify_quality_extension
    from tonal.notes import chord_quality, root_notes

    match = _LETTER_ROOT.match(symbol.strip())
    if not match or match.group(1) not in root_notes:
        return None
    intervals = chord_quality.get(_simplify_quality_extension(match.group(2)))
    if intervals is None:
        return None
    return [root_notes[match.group(1)] + int(i) for i in intervals]


def music21_resolver(
    symbol: str, *, transpose: int = DFLT_CHORD_TRANSPOSE_SEMITONES
) -> list[int]:
    """
    Resolve chord symbol using music21 library (alternative).

    Music21 is a comprehensive music analysis library. It provides more
    sophisticated chord parsing but has heavier dependencies.

    Args:
        symbol: Chord symbol
        transpose: Semitone offset to apply (default: -12)

    Returns:
        List of MIDI note numbers, the bass first (it can be very low once transposed:
        the built-in engine moves it to its own range)

    Note:
        Requires: pip install music21
        This is provided as an alternative for advanced use cases.
        Consider using tonal_resolver for standard accompaniment generation.
    """
    from .chord_resolvers import resolve_with_music21

    return [n + transpose for n in resolve_with_music21(symbol)]


# Global default resolver (can be customized)
_default_resolver: ChordResolver = tonal_resolver


def get_chord_resolver() -> ChordResolver:
    """
    Get the current default chord resolver.

    Returns:
        The active chord resolution function

    Example:
        >>> resolver = get_chord_resolver()
        >>> notes = resolver("C")
        >>> len(notes) > 0
        True
    """
    return _default_resolver


def set_chord_resolver(resolver: ChordResolver) -> None:
    """
    Set the default chord resolver.

    This enables global customization of chord-to-notes resolution.

    Args:
        resolver: A function that takes a chord symbol (str) and returns MIDI notes (list[int])

    Example:
        >>> def my_resolver(symbol: str) -> list[int]:
        ...     # Custom chord voicing logic
        ...     return [60, 64, 67]  # C major triad
        >>> previous = get_chord_resolver()
        >>> set_chord_resolver(my_resolver)
        >>> chord_to_notes("Dm7")
        [60, 64, 67]
        >>> set_chord_resolver(previous)  # put the default back: the setting is process-global
    """
    global _default_resolver
    _default_resolver = resolver


def chord_to_notes(symbol: str) -> list[int]:
    """
    Convert chord symbol to MIDI notes using the current default resolver.

    This is the main entry point for chord resolution in accompy.

    Args:
        symbol: Chord symbol (e.g., "Dm7", "G7")

    Returns:
        List of MIDI note numbers

    Example:
        >>> notes = chord_to_notes("C")
        >>> len(notes) > 0
        True
    """
    return _default_resolver(symbol)


# Backward-compatible alias used in tests
_basic_chord_to_notes = tonal_resolver
