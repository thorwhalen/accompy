"""
Utility functions for chord parsing and normalization.

Contains helpers for chord symbol normalization, chord string parsing,
and iReal URL parsing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional

from .chord_spelling import is_no_chord


#: The suffix rewrites :func:`normalize_chord_symbol` applies: each ``old`` becomes
#: ``new`` at the end of the symbol or of a part before a slash (longest ``old`` wins).
CHORD_SYMBOL_REPLACEMENTS = (
    ("maj7", "^7"),
    ("Maj7", "^7"),
    ("M7", "^7"),
    ("maj9", "^9"),
    ("Maj9", "^9"),
    ("M9", "^9"),
    ("maj", "^"),
    ("Maj", "^"),
    ("min7", "-7"),
    ("mi7", "-7"),
    ("mi9", "-9"),
    ("min", "-"),
    ("mi", "-"),
    ("m7", "-7"),
    ("m9", "-9"),
    ("m", "-"),
    ("dim7", "o7"),
    ("dim", "o"),
    ("\u00b07", "o7"),
    ("\u00b0", "o"),
    ("m7b5", "h7"),
    ("ø7", "h7"),
    ("ø", "h"),
    ("sus2", "sus2"),
    ("add9", "add9"),
    ("add2", "add2"),
)

# Longest first (a stable sort: equal lengths keep the table's order).
_REPLACEMENTS_LONGEST_FIRST = sorted(
    CHORD_SYMBOL_REPLACEMENTS, key=lambda pair: len(pair[0]), reverse=True
)

#: Symbols :func:`normalize_chord_symbol` returns unchanged (no chord, or a repeat sign).
UNNORMALIZED_SYMBOLS = ("", "n", "N.C.", "NC", "%", "x")


def normalize_chord_symbol(symbol: str) -> str:
    """
    Normalize chord symbols to a standard format.

    Handles conversions like:
    - Cm -> C-
    - Cmaj7 -> C^7
    - Cdim, C° -> Co
    - CM7, CMaj7 -> C^7; Cmi7 -> C-7
    - Cm7b5 -> Ch7 (half-diminished)

    Each ``/``-separated part of the symbol has its longest matching suffix from
    :data:`CHORD_SYMBOL_REPLACEMENTS` rewritten, once (so ``dim`` is never read as a
    word ending in ``m``).

    Example:
        >>> normalize_chord_symbol("Cmaj7")
        'C^7'
        >>> normalize_chord_symbol("Dm7b5")
        'Dh7'
        >>> normalize_chord_symbol("Cdim7"), normalize_chord_symbol("Bbm7/F")
        ('Co7', 'Bb-7/F')
    """
    symbol = symbol.strip()
    if not symbol or symbol in UNNORMALIZED_SYMBOLS:
        return symbol
    return "/".join(_rewrite_suffix(part) for part in symbol.split("/"))


def _rewrite_suffix(part: str) -> str:
    """``part`` with its longest suffix in :data:`CHORD_SYMBOL_REPLACEMENTS` rewritten."""
    for old, new in _REPLACEMENTS_LONGEST_FIRST:
        if part.endswith(old):
            return part[: -len(old)] + new
    return part


#: Parentheses that belong to the symbol before them: no chord is named inside.
_SYMBOL_PARENTHESES = re.compile(r"(?<=\S)\([^()A-G]*\)")


def split_symbols(text: str) -> list[str]:
    """The whitespace-separated symbols of ``text``.

    A space inside the parentheses of a symbol does not end it, and is left out (or is a
    comma, when it parts two alterations). A group of roman numerals is one of chords; a
    group right after a Nashville number is read as its alterations.

    Example:
        >>> split_symbols("Dm7 G7(b9, #5) C7(9 13)")
        ['Dm7', 'G7(b9,#5)', 'C7(9,13)']
        >>> split_symbols("C (Am D)")  # a group of chords, not a part of C
        ['C', '(Am', 'D)']
        >>> split_symbols("I(IV V)")
        ['I(IV', 'V)']
    """
    return _SYMBOL_PARENTHESES.sub(lambda m: _without_spaces(m[0]), text).split()


#: A part of a group that names a chord by its degree: ``(IV``, ``bVII)``.
_ROMAN_NUMERAL = re.compile(r"\(?[b#]*[iIvV]")


def _without_spaces(alterations: str) -> str:
    """``(b9, #5)`` or ``(b9 #5)`` as ``(b9,#5)``, and ``(add 9)`` as ``(add9)``."""
    parts = alterations.split()
    if any(map(_ROMAN_NUMERAL.match, parts)):
        return alterations
    joined = ""
    for part in parts:
        parted = joined[-1:] in {*"0123456789"} and part[0] not in ",)"
        joined += ("," if parted else "") + part
    return joined


def parse_chord_string(chord_string: str) -> list[list[str]]:
    """
    Parse a chord string into measures, each containing chord symbols.

    Example:
        >>> parse_chord_string("| C | Am | F | G |")
        [['C'], ['A-'], ['F'], ['G']]
        >>> parse_chord_string("| C Am | F G |")
        [['C', 'A-'], ['F', 'G']]
    """
    # Clean up
    chord_string = chord_string.strip()

    # Split by bar lines if present
    if "|" in chord_string:
        parts = [p.strip() for p in chord_string.split("|") if p.strip()]
    else:
        # Space-separated, one chord per bar
        parts = [[c] for c in split_symbols(chord_string)]
        return [[normalize_chord_symbol(c) for c in measure] for measure in parts]

    measures = []
    last_chord = None

    for part in parts:
        chords_in_bar = split_symbols(part)
        normalized = []

        for chord in chords_in_bar:
            if chord in ("%", "x"):
                # Repeat previous bar
                chord = last_chord if last_chord else "C"
            chord = normalize_chord_symbol(chord)
            normalized.append(chord)
            last_chord = chord

        if normalized:
            measures.append(normalized)

    return measures


def parse_time_sig(ts_str: Optional[str]) -> tuple[int, int]:
    """
    Parse time signature string like '4/4' into tuple.

    Example:
        >>> parse_time_sig("3/4")
        (3, 4)
        >>> parse_time_sig("6/8")
        (6, 8)
        >>> parse_time_sig(None)
        (4, 4)
    """
    if not ts_str:
        return (4, 4)
    if isinstance(ts_str, tuple):
        return ts_str  # already a tuple
    try:
        parts = ts_str.split("/")
        return (int(parts[0]), int(parts[1]))
    except (ValueError, IndexError, AttributeError):
        return (4, 4)


def parse_ireal_url(url: str):
    """
    Parse an iReal Pro URL (``irealb://`` or ``irealbook://``) into a Score.

    Decoding is :func:`accompy.ireal.decode_ireal_url`; the Score is the first tune of
    the URL that has chords, each bar the list of its chords as written (iReal chord
    notation). Raises ``ValueError`` when no tune has chords.

    >>> score = parse_ireal_url("irealbook://Blues=Me=Swing=F=n=[T34F7 |Bb7 Bo7 |C7 Z")
    >>> score.measures, score.time_signature
    ([['F7'], ['Bb7', 'Bo7'], ['C7']], (3, 4))
    """
    from .base import Score
    from .ireal import decode_ireal_url

    for tune in decode_ireal_url(url):
        measures = [bar for bar in tune.measures if bar]
        if measures:
            return Score(
                measures=measures,
                title=tune.title or "Untitled",
                composer=tune.composer,
                key=tune.key or "C",
                time_signature=tune.time_signature,
            )
    raise ValueError("No chords found in iReal Pro URL")


def parse_ireal_html(html_path: str) -> "Score":
    """
    Extract a Score from an iReal Pro HTML export file.

    iReal Pro can export songs as HTML files containing an ``irealb://`` link.
    This function reads the file, extracts that link, and parses it into a
    :class:`Score`.

    Args:
        html_path: Path to the HTML file exported from iReal Pro.

    Returns:
        A Score with measures, title, key, and time signature.

    Raises:
        FileNotFoundError: If *html_path* does not exist.
        ValueError: If no iReal URL is found in the HTML.

    Example::

        >>> score = parse_ireal_html("/path/to/song.html")  # doctest: +SKIP
        >>> score.title  # doctest: +SKIP
        'Autumn Leaves'
    """
    path = Path(html_path)
    html = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r'href="(irealb://[^"]+)"', html)
    if not match:
        # Maybe the file *is* a raw iReal URL
        stripped = html.strip()
        if stripped.startswith(("irealb://", "irealbook://")):
            return parse_ireal_url(stripped)
        raise ValueError(f"No iReal URL found in {html_path}")
    return parse_ireal_url(match.group(1))


#: By how many beats durations may miss a bar line and still end on it: more than what
#: times rounded to a millisecond are off, and too short for a chord.
_BAR_TOLERANCE = 0.02


#: The shortest silence, in beats, that a bar of a Score can show: its chords share it by
#: whole beats, so a shorter one would silence more than it lasts.
_SHORTEST_SILENCE = 1


def _with_whole_silences(chords: Iterable) -> list[tuple[str, float]]:
    """``chords`` normalized, silences in a row joined, and those too short to show given
    to the chord before (at the start, to the one after), so that every beat is kept.

    >>> _with_whole_silences([("C", 3.5), ("N.C.", 0.5), ("F", 2), ("n", 0.5), ("NC", 1.5)])
    [('C', 4.0), ('F', 2), ('n', 2.0)]
    """
    joined: list[tuple[str, float]] = []
    for chord, beats in chords:
        chord = normalize_chord_symbol(chord)
        if beats <= 0:
            continue
        if joined and is_no_chord(chord) and is_no_chord(joined[-1][0]):
            joined[-1] = (joined[-1][0], joined[-1][1] + beats)
        else:
            joined.append((chord, beats))
    if len(joined) < 2:
        return joined

    kept: list[tuple[str, float]] = []
    lead = 0
    for chord, beats in joined:
        if beats >= _SHORTEST_SILENCE or not is_no_chord(chord):
            kept.append((chord, lead + beats))
            lead = 0
        elif kept:
            kept[-1] = (kept[-1][0], kept[-1][1] + beats)
        else:
            lead = beats
    return kept


def score_from_chord_specs(
    chords: Iterable,  # ChordSpec
    *,
    title: str = "Untitled",
    key: str = "C",
    time_signature: tuple[int, int] = (4, 4),
):
    """
    Create a `Score` from `(chord, beats)` pairs.

    A chord that is still sounding at the end of a bar goes on in the next one. A bar has
    no beats of its own, only chords in their order, so a bar of ``C`` for one beat and
    ``G`` for three reads as ``C G``. A no-chord symbol (``N.C.``) takes its beats like a
    chord; a silence of less than a beat goes to the chord before it.

    Example:
        >>> score_from_chord_specs([("C", 2), ("G", 4), ("Am", 2), ("F", 8)]).measures
        [['C', 'G'], ['G', 'A-'], ['F'], ['F']]
        >>> score_from_chord_specs([("C", 4), ("N.C.", 4), ("F", 4)]).measures
        [['C'], ['N.C.'], ['F']]
    """
    from .base import Score

    beats_per_bar = time_signature[0]

    measures: list[list[str]] = []
    current_bar: list[str] = []
    current_beats: float = 0.0

    for chord, beats in _with_whole_silences(chords):
        left = float(beats)
        if current_bar:
            room = beats_per_bar - current_beats
            current_bar.append(chord)
            current_beats += min(left, room)
            left -= room
            if current_beats >= beats_per_bar - _BAR_TOLERANCE:
                measures.append(current_bar)
                current_bar = []
            if left <= _BAR_TOLERANCE:
                continue

        full_bars = int((left + _BAR_TOLERANCE) // beats_per_bar)
        measures += [[chord] for _ in range(full_bars)]
        left -= full_bars * beats_per_bar
        if left > _BAR_TOLERANCE or not full_bars and left > 0:
            current_bar = [chord]
            current_beats = left

    if current_bar:
        measures.append(current_bar)

    return Score(measures=measures, title=title, key=key, time_signature=time_signature)


# ---------------------------------------------------------------------------
# Transposition helpers
# ---------------------------------------------------------------------------

_SHARP_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_FLAT_NOTES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_NOTE_TO_SEMITONE = {
    n: i for notes in [_SHARP_NOTES, _FLAT_NOTES] for i, n in enumerate(notes)
}
# Add enharmonic extras
_NOTE_TO_SEMITONE.update({"Fb": 4, "E#": 5, "Cb": 11, "B#": 0})

_FLAT_KEYS = frozenset({"F", "Bb", "Eb", "Ab", "Db", "Gb"})


def transpose_note(
    name: str, semitones: int, *, use_flat: Optional[bool] = None
) -> str:
    """Transpose a single note name by *semitones*.

    Args:
        name: Note name like ``"C"``, ``"Eb"``, ``"F#"``.
        semitones: Number of semitones (positive = up, negative = down).
        use_flat: Force flat (True) or sharp (False) spelling.
            ``None`` (default) uses flats for downward transposition.

    Example:
        >>> transpose_note("C", 5)
        'F'
        >>> transpose_note("A", -2)
        'G'
        >>> transpose_note("C", 1, use_flat=True)
        'Db'
    """
    if name not in _NOTE_TO_SEMITONE:
        return name
    idx = (_NOTE_TO_SEMITONE[name] + semitones) % 12
    if use_flat is None:
        use_flat = semitones < 0
    notes = _FLAT_NOTES if use_flat else _SHARP_NOTES
    return notes[idx]


def transpose_chord(
    chord: str, semitones: int, *, use_flat: Optional[bool] = None
) -> str:
    """Transpose a chord symbol by *semitones*.

    Handles slash chords (e.g. ``"C6/E"``).

    Args:
        chord: Chord symbol like ``"Am7"``, ``"C6/E"``, ``"G#o"``.
        semitones: Number of semitones.
        use_flat: Force flat/sharp spelling (see :func:`transpose_note`).

    Example:
        >>> transpose_chord("Am7", 2)
        'Bm7'
        >>> transpose_chord("C6/E", 5)
        'F6/A'
        >>> transpose_chord("G#o", -2, use_flat=True)
        'Gbo'
    """
    if not chord or chord in ("", "N.C.", "NC"):
        return chord

    # Handle slash chords
    if "/" in chord:
        parts = chord.split("/", 1)
        main = transpose_chord(parts[0], semitones, use_flat=use_flat)
        bass = transpose_chord(parts[1], semitones, use_flat=use_flat)
        return f"{main}/{bass}"

    match = re.match(r"^([A-G][#b]?)(.*)", chord)
    if not match:
        return chord

    root, quality = match.group(1), match.group(2)
    new_root = transpose_note(root, semitones, use_flat=use_flat)
    return new_root + quality


def transpose_score(score, target_key: str) -> "Score":
    """Transpose a :class:`Score` to a new key.

    The spelling (sharp vs flat) is chosen automatically based on the
    *target_key*.

    Args:
        score: A :class:`Score` instance.
        target_key: Target key, e.g. ``"Eb"``, ``"G"``, ``"F#"``.

    Returns:
        A new Score in the target key with an updated title.

    Example:
        >>> from accompy import Score
        >>> s = Score.from_string("| C | Am | F | G |", key="C")
        >>> t = transpose_score(s, "G")
        >>> [m[0] for m in t.measures]
        ['G', 'E-', 'C', 'D']
    """
    from .base import Score as _Score

    src_idx = _NOTE_TO_SEMITONE.get(score.key, 0)
    tgt_idx = _NOTE_TO_SEMITONE.get(target_key, 0)
    semitones = tgt_idx - src_idx
    use_flat = "b" in target_key or target_key in _FLAT_KEYS

    new_measures = [
        [transpose_chord(c, semitones, use_flat=use_flat) for c in measure]
        for measure in score.measures
    ]
    return _Score(
        measures=new_measures,
        title=f"{score.title} ({target_key})",
        composer=score.composer,
        key=target_key,
        time_signature=score.time_signature,
    )
