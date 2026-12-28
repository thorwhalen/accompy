"""
Chord sheet parsers — convert various text formats to ChordSequence.

Registered converters: ChordSheet -> ChordSequence

Supported formats:
- Plain text: "C Am F G" or "| Dm7 | G7 | Cmaj7 |"
- iReal Pro URLs: "irealb://..."
- ChordPro: "[C]lyrics [Am]more lyrics"
- MusicGen-Chord format: "C D:min G:7 C" (space-separated bars)

Each parser is registered in the global converter registry so you can do::

    from accompy.wips.types import convert, ChordSheet, ChordSequence
    cs = convert(ChordSheet("| Dm7 | G7 | Cmaj7 |"), ChordSequence)
"""

from __future__ import annotations

import numbers
import re

from .converters import ChordSequence, ChordSheet, converter
from .util import split_symbols


_SIGNATURE_RE = re.compile(r"([0-9]+)/([0-9]+)")


def check_time_signature(time_signature) -> tuple[int, int]:
    """``(beats, unit)`` from ``(3, 4)``, ``[3, 4]`` or ``"3/4"``; ValueError for anything else.

    >>> check_time_signature("3/4"), check_time_signature([6, 8])
    ((3, 4), (6, 8))
    >>> check_time_signature((0, 4))
    Traceback (most recent call last):
    ...
    ValueError: time_signature must be (beats, unit) of positive ints or "beats/unit", not (0, 4)
    """
    if isinstance(time_signature, str):
        match = _SIGNATURE_RE.fullmatch(time_signature.strip())
        parts = tuple(int(g) for g in match.groups()) if match else None
    elif isinstance(time_signature, (tuple, list)) and len(time_signature) == 2:
        parts = tuple(time_signature)
    else:
        parts = None

    def whole(n) -> bool:  # an int of any kind (numpy's too), never a bool or a float
        return isinstance(n, numbers.Integral) and not isinstance(n, bool)

    if parts is None or not all(whole(n) and n > 0 for n in parts):
        raise ValueError(
            'time_signature must be (beats, unit) of positive ints or "beats/unit", '
            f"not {time_signature!r}"
        )
    return tuple(int(n) for n in parts)


def _resolve_time_signature(
    time_signature, beats_per_bar: int
) -> tuple[tuple[int, int], int]:
    """``(signature, beats_per_bar)`` for a parser's ``time_signature`` and ``beats_per_bar``.

    A given signature (``(3, 4)``, ``"3/4"``) is checked and sets the bar. ``None`` or an empty
    one keeps ``beats_per_bar``, labelled ``(beats_per_bar, 4)``. Anything else, a numpy array
    included, is ``check_time_signature``'s ValueError.

    >>> _resolve_time_signature("3/4", 4), _resolve_time_signature(None, 6), _resolve_time_signature((), 3)
    (((3, 4), 3), ((6, 4), 6), ((3, 4), 3))
    """
    if time_signature is None or (
        isinstance(time_signature, (str, tuple, list)) and not time_signature
    ):
        time_signature = (beats_per_bar, 4)
    signature = check_time_signature(time_signature)
    return signature, signature[0]


# ---------------------------------------------------------------------------
# Plain-text chord sheet parser
# ---------------------------------------------------------------------------


def parse_plain_text(
    sheet: str | ChordSheet,
    *,
    beats_per_bar: int = 4,
    tempo: int = 120,
    title: str = "",
    key: str = "C",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Parse a plain-text chord sheet into a ChordSequence.

    Supports:
    - Bar-line format: "| C | Am | F | G |"
    - Multi-chord bars: "| C Am | F G |"
    - Space-separated: "C Am F G"
    - Repeat markers: "%" repeats previous chord/bar
    - Silent bars: "| C | N.C. | F |"

    An empty bar (``| C | | F |``) is ignored, as it is in ``||`` and at a line break.

    >>> cs = parse_plain_text("| Dm7 | G7 | Cmaj7 |")
    >>> cs.symbols
    ['Dm7', 'G7', 'Cmaj7']
    >>> cs.durations
    [4.0, 4.0, 4.0]

    >>> cs = parse_plain_text("| C Am | F G |")
    >>> cs.symbols
    ['C', 'Am', 'F', 'G']
    >>> cs.durations
    [2.0, 2.0, 2.0, 2.0]

    >>> cs = parse_plain_text("C Am F G")
    >>> len(cs)
    4
    """
    sheet = str(sheet).strip()
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )
    chords: list[tuple[str, float]] = []

    if "|" in sheet:
        # Bar-line format
        bars = [b.strip() for b in sheet.split("|") if b.strip()]
        last_chord = "C"
        for bar in bars:
            symbols = split_symbols(bar)
            beats_each = beats_per_bar / len(symbols) if symbols else beats_per_bar
            for sym in symbols:
                if sym in ("%", "x"):
                    sym = last_chord
                chords.append((sym, float(beats_each)))
                last_chord = sym
    else:
        # Space-separated, one chord per bar
        symbols = split_symbols(sheet)
        last_chord = "C"
        for sym in symbols:
            if sym in ("%", "x"):
                sym = last_chord
            chords.append((sym, float(beats_per_bar)))
            last_chord = sym

    return ChordSequence(
        chords=chords,
        title=title,
        key=key,
        tempo=tempo,
        time_signature=time_signature,
    )


#: Beats per bar for chord sheets that do not say (an iReal URL carries its own meter).
_DEFAULT_BEATS_PER_BAR = 4


# ---------------------------------------------------------------------------
# iReal Pro URL parser
# ---------------------------------------------------------------------------


def parse_ireal_url(
    url: str | ChordSheet,
    *,
    beats_per_bar: int | None = None,
) -> ChordSequence:
    """Parse an iReal Pro URL into a ChordSequence; a bar's chords share it evenly.

    Decoding is :func:`accompy.ireal.decode_ireal_url`; the first tune with chords is
    used. Bars last ``beats_per_bar`` beats, by default the tune's time-signature
    numerator. Raises ``ValueError`` when no tune has chords.

    >>> cs = parse_ireal_url("irealbook://Blues=Me=Swing=F=n=[T34F7 |Bb7 Bo7 Z")
    >>> cs.chords, cs.time_signature
    ([('F7', 3.0), ('Bb7', 1.5), ('Bo7', 1.5)], (3, 4))
    """
    from .ireal import decode_ireal_url

    for tune in decode_ireal_url(str(url)):
        chords = tune.chord_specs(beats_per_bar=beats_per_bar)
        if chords:
            return ChordSequence(
                chords=chords,
                title=tune.title or "",
                key=tune.key or "C",
                tempo=tune.tempo or 120,
                time_signature=tune.time_signature,
            )
    raise ValueError("No chords found in iReal Pro URL")


# ---------------------------------------------------------------------------
# ChordPro parser
# ---------------------------------------------------------------------------


#: ChordPro directive shorthands that open a section, and the label each implies.
_SECTION_STARTS = {
    "start_of_verse": "Verse",
    "sov": "Verse",
    "start_of_chorus": "Chorus",
    "soc": "Chorus",
    "start_of_bridge": "Bridge",
    "sob": "Bridge",
    "start_of_tab": "Tab",
    "sot": "Tab",
}
_SECTION_ENDS = {
    "end_of_verse",
    "eov",
    "end_of_chorus",
    "eoc",
    "end_of_bridge",
    "eob",
    "end_of_tab",
    "eot",
}
#: A bare ``[Chorus]`` line is a section marker, not a chord.
_BARE_SECTION = re.compile(
    r"^\s*\[\s*((?:pre[- ]?)?(?:verse|chorus|bridge|intro|outro|refrain|solo|"
    r"interlude|instrumental|tag|coda|hook|break)\b[^\]]*)\]\s*$",
    re.IGNORECASE,
)
_DIRECTIVE = re.compile(r"^\s*\{\s*([a-z_]+)\s*(?::\s*(.*?))?\s*\}\s*$", re.IGNORECASE)
_CHORD_IN_BRACKETS = re.compile(r"\[([A-G][^\]]*)\]")


def _chordpro_sections(sheet: str) -> list[tuple[str, list[str]]]:
    """``[(label, chord symbols)]`` in order; chords before any section are labelled ``""``."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    in_block = False

    def open_section(label: str) -> None:
        if sections[-1][0] == "" and not sections[-1][1]:
            sections.pop()  # an empty unlabelled lead-in is not a section
        sections.append((label, []))

    for line in sheet.splitlines():
        directive = _DIRECTIVE.match(line)
        if directive:
            name, arg = directive.group(1).lower(), (directive.group(2) or "").strip()
            if name in _SECTION_STARTS:
                open_section(arg or _SECTION_STARTS[name])
                in_block = True
            elif name in _SECTION_ENDS:
                in_block = False
            elif (
                name in ("comment", "c", "comment_italic", "ci")
                and arg
                and not in_block
            ):
                if re.match(
                    r"(?:pre[- ]?)?(verse|chorus|bridge|intro|outro|refrain|solo|"
                    r"interlude|instrumental|tag|coda|hook|break)\b",
                    arg,
                    re.I,
                ):
                    open_section(arg)
            continue
        bare = _BARE_SECTION.match(line)
        if bare:
            open_section(bare.group(1).strip())
            continue
        sections[-1][1].extend(
            sym for sym in _CHORD_IN_BRACKETS.findall(line) if sym.strip()
        )
    return [(label, chords) for label, chords in sections if chords or label]


def parse_chordpro(
    sheet: str | ChordSheet,
    *,
    beats_per_bar: int = 4,
    tempo: int = 120,
    title: str = "",
    key: str = "C",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Parse ChordPro format into a ChordSequence, keeping the section structure.

    ChordPro embeds chords in brackets within lyrics:
    "[Am]Hello [G]world [C]"

    Extracts the chord symbols, one per bar by default. Sections come from the
    ``{start_of_verse}`` / ``{soc}`` / ``{start_of_bridge: label}`` directives
    (and ``{comment: Chorus}``) or a bare ``[Chorus]`` line; they land in
    ``ChordSequence.sections`` as ``(label, start, stop)`` ranges over the chords.

    >>> cs = parse_chordpro("[Am]Hello [G]world [C]")
    >>> cs.symbols
    ['Am', 'G', 'C']
    >>> cs = parse_chordpro("{sov}\\n[Am]la [G]la\\n{eov}\\n[Chorus]\\n[C]sing [F]out")
    >>> cs.sections
    [('Verse', 0, 2), ('Chorus', 2, 4)]

    A ``time_signature`` sets the bar (as in :func:`parse_plain_text`) and is kept:

    >>> cs = parse_chordpro("[C]la [G]la", time_signature=(3, 4))
    >>> cs.durations, cs.time_signature
    ([3.0, 3.0], (3, 4))
    """
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )
    sheet = str(sheet)
    sections = _chordpro_sections(sheet)
    symbols = [sym for _, chords in sections for sym in chords]

    # Metadata directives win over the title and key given
    title_match = re.search(r"\{title:\s*([^}]+)\}", sheet, re.IGNORECASE)
    if title_match:
        title = title_match.group(1).strip()
    key_match = re.search(r"\{key:\s*([^}]+)\}", sheet, re.IGNORECASE)
    if key_match:
        key = key_match.group(1).strip()
    tempo_match = re.search(r"\{tempo:\s*(\d+)\}", sheet, re.IGNORECASE)
    if tempo_match:
        tempo = int(tempo_match.group(1))

    ranges, start = [], 0
    for label, chords in sections:
        if label:
            ranges.append((label, start, start + len(chords)))
        start += len(chords)
    chords = [(sym, float(beats_per_bar)) for sym in symbols]
    return ChordSequence(
        chords=chords,
        title=title,
        key=key,
        tempo=tempo,
        sections=ranges,
        time_signature=time_signature,
    )


# ---------------------------------------------------------------------------
# MusicGen-Chord format parser
# ---------------------------------------------------------------------------


#: What stands between two commas, those inside the parentheses of a symbol
#: (``Dm7(9,11)``) left out of account.
_BETWEEN_COMMAS = re.compile(r"(?:^|,)((?:\([^()A-G]*\)|[^,])*)")


def parse_musicgen_chord_format(
    sheet: str | ChordSheet,
    *,
    beats_per_bar: int = 4,
    tempo: int = 120,
    title: str = "",
    key: str = "C",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Parse MusicGen-Chord text format into ChordSequence.

    MusicGen-Chord uses space-separated bars with colon for quality:
    "C D:min G:7 C" means C | Dm | G7 | C

    Within a bar, comma separates chords:
    "C:maj,G:maj E:min,A:min" means C G | Em Am

    >>> cs = parse_musicgen_chord_format("C D:min G:7 C")
    >>> cs.symbols
    ['C', 'D:min', 'G:7', 'C']
    >>> cs.durations
    [4.0, 4.0, 4.0, 4.0]

    >>> cs = parse_musicgen_chord_format("C:maj,G:maj E:min")
    >>> len(cs)
    3

    A comma inside the parentheses of a symbol is a part of it:

    >>> parse_musicgen_chord_format("Dm7(9,11),G:7 C").symbols
    ['Dm7(9,11)', 'G:7', 'C']
    """
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )
    sheet = str(sheet).strip()
    bars = split_symbols(sheet)
    chords: list[tuple[str, float]] = []

    for bar in bars:
        sub_chords = _BETWEEN_COMMAS.findall(bar)
        beats_each = beats_per_bar / len(sub_chords)
        for sc in sub_chords:
            chords.append((sc.strip(), float(beats_each)))

    return ChordSequence(
        chords=chords,
        title=title,
        key=key,
        tempo=tempo,
        time_signature=time_signature,
    )


# ---------------------------------------------------------------------------
# Roman numeral parser
# ---------------------------------------------------------------------------

# Map scale degrees to semitone intervals (major scale)
_MAJOR_SCALE_INTERVALS = [0, 2, 4, 5, 7, 9, 11]

# Note names for building chord symbols
_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Roman numeral to degree (1-indexed)
_ROMAN_TO_DEGREE = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "i": 1,
    "ii": 2,
    "iii": 3,
    "iv": 4,
    "v": 5,
    "vi": 6,
    "vii": 7,
}

# Regex for Roman numeral chord tokens
_ROMAN_PATTERN = re.compile(
    r"(b|#)?"  # optional accidental
    r"(VII|VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)"  # numeral
    r"(.*)",  # quality suffix
    re.IGNORECASE,
)


def _key_to_semitone(key: str) -> int:
    """Convert a key name to semitone offset from C."""
    letter = key[0].upper()
    acc = key[1:] if len(key) > 1 else ""
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter]
    for ch in acc:
        if ch == "#":
            base += 1
        elif ch == "b":
            base -= 1
    return base % 12


def _roman_to_chord_symbol(token: str, key: str = "C", use_flats: bool = False) -> str:
    """Convert a Roman numeral token to a standard chord symbol.

    >>> _roman_to_chord_symbol("ii7", "C")
    'Dm7'
    >>> _roman_to_chord_symbol("V7", "C")
    'G7'
    >>> _roman_to_chord_symbol("Imaj7", "C")
    'Cmaj7'
    >>> _roman_to_chord_symbol("bVII7", "C")
    'Bb7'
    """
    m = _ROMAN_PATTERN.match(token)
    if not m:
        return token  # Not a Roman numeral, return as-is

    accidental_str, numeral, quality = m.groups()
    is_minor = numeral == numeral.lower()
    degree = _ROMAN_TO_DEGREE.get(
        numeral.upper() if not numeral[0].isupper() else numeral
    )
    if degree is None:
        degree = _ROMAN_TO_DEGREE.get(numeral.lower(), 1)

    # Calculate root note
    key_offset = _key_to_semitone(key)
    scale_interval = _MAJOR_SCALE_INTERVALS[degree - 1]
    root_semitone = (key_offset + scale_interval) % 12

    # Apply accidental
    use_flat_for_note = use_flats
    if accidental_str == "b":
        root_semitone = (root_semitone - 1) % 12
        use_flat_for_note = True  # flat accidental -> use flat spelling
    elif accidental_str == "#":
        root_semitone = (root_semitone + 1) % 12

    names = _NOTE_NAMES_FLAT if use_flat_for_note else _NOTE_NAMES
    root_name = names[root_semitone]

    # Determine quality
    if is_minor and not quality:
        quality = "m"
    elif is_minor and quality and not quality.startswith("m"):
        # e.g., "ii7" -> "Dm7" (minor 7th)
        quality = "m" + quality

    return root_name + quality


def parse_roman_numeral(
    sheet: str | ChordSheet,
    *,
    key: str = "C",
    beats_per_bar: int = 4,
    tempo: int = 120,
    title: str = "",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Parse Roman numeral notation into a ChordSequence.

    Supports:
    - Upper case for major: I, IV, V
    - Lower case for minor: ii, vi, iii
    - Quality suffixes: ii7, V7, Imaj7, viidim, viio, iim7b5
    - Accidentals: bVII, #IV
    - Bar lines: "| ii7 | V7 | Imaj7 |"
    - Space-separated: "I IV V I"

    >>> cs = parse_roman_numeral("| ii7 | V7 | Imaj7 |", key="C")
    >>> cs.symbols
    ['Dm7', 'G7', 'Cmaj7']

    >>> cs = parse_roman_numeral("I IV V I", key="G")
    >>> cs.symbols
    ['G', 'C', 'D', 'G']

    >>> cs = parse_roman_numeral("| ii7 | V7 | Imaj7 |", key="F")
    >>> cs.symbols
    ['Gm7', 'C7', 'Fmaj7']
    """
    sheet = str(sheet).strip()
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )

    # Check for flat keys to use flat note names
    use_flats = "b" in key[1:] or key[0] in "F"
    chords: list[tuple[str, float]] = []

    if "|" in sheet:
        bars = [b.strip() for b in sheet.split("|") if b.strip()]
        last_chord = "C"
        for bar in bars:
            tokens = split_symbols(bar)
            beats_each = beats_per_bar / len(tokens) if tokens else beats_per_bar
            for tok in tokens:
                if tok in ("%", "x"):
                    sym = last_chord
                else:
                    sym = _roman_to_chord_symbol(tok, key=key, use_flats=use_flats)
                chords.append((sym, float(beats_each)))
                last_chord = sym
    else:
        tokens = split_symbols(sheet)
        last_chord = "C"
        for tok in tokens:
            if tok in ("%", "x"):
                sym = last_chord
            else:
                sym = _roman_to_chord_symbol(tok, key=key, use_flats=use_flats)
            chords.append((sym, float(beats_per_bar)))
            last_chord = sym

    return ChordSequence(
        chords=chords,
        title=title,
        key=key,
        tempo=tempo,
        time_signature=time_signature,
    )


# ---------------------------------------------------------------------------
# Nashville number system parser
# ---------------------------------------------------------------------------

_NASHVILLE_PATTERN = re.compile(
    r"(b|#)?"  # optional accidental
    r"([1-7])"  # scale degree number
    r"(.*)",  # quality suffix (m, m7, maj7, dim, aug, etc.)
)


def _nashville_to_chord_symbol(
    token: str, key: str = "C", use_flats: bool = False
) -> str:
    """Convert a Nashville number token to a standard chord symbol.

    >>> _nashville_to_chord_symbol("1", "C")
    'C'
    >>> _nashville_to_chord_symbol("2m7", "C")
    'Dm7'
    >>> _nashville_to_chord_symbol("5", "C")
    'G'
    >>> _nashville_to_chord_symbol("b7", "C")
    'Bb'
    """
    m = _NASHVILLE_PATTERN.match(token)
    if not m:
        return token

    accidental_str, degree_str, quality = m.groups()
    degree = int(degree_str)

    key_offset = _key_to_semitone(key)
    scale_interval = _MAJOR_SCALE_INTERVALS[degree - 1]
    root_semitone = (key_offset + scale_interval) % 12

    use_flat_for_note = use_flats
    if accidental_str == "b":
        root_semitone = (root_semitone - 1) % 12
        use_flat_for_note = True  # flat accidental -> use flat spelling
    elif accidental_str == "#":
        root_semitone = (root_semitone + 1) % 12

    names = _NOTE_NAMES_FLAT if use_flat_for_note else _NOTE_NAMES
    root_name = names[root_semitone]

    return root_name + quality


def parse_nashville(
    sheet: str | ChordSheet,
    *,
    key: str = "C",
    beats_per_bar: int = 4,
    tempo: int = 120,
    title: str = "",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Parse Nashville number system notation into a ChordSequence.

    Nashville numbers use scale degree numbers instead of note names:
    - "1 4 5 1" in C = C F G C
    - Quality suffixes: "2m7 5 1maj7"
    - Accidentals: "b7" = flat seventh scale degree
    - Bar lines supported: "| 2m7 | 5 | 1maj7 |"

    >>> cs = parse_nashville("| 2m7 | 5 | 1maj7 |", key="C")
    >>> cs.symbols
    ['Dm7', 'G', 'Cmaj7']

    >>> cs = parse_nashville("1 4 5 1", key="G")
    >>> cs.symbols
    ['G', 'C', 'D', 'G']

    >>> cs = parse_nashville("| 2m7 | 57 | 1maj7 |", key="Bb")
    >>> cs.symbols
    ['Cm7', 'F7', 'Bbmaj7']
    """
    sheet = str(sheet).strip()
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )
    use_flats = "b" in key[1:] or key[0] in "F"
    chords: list[tuple[str, float]] = []

    if "|" in sheet:
        bars = [b.strip() for b in sheet.split("|") if b.strip()]
        last_chord = "C"
        for bar in bars:
            tokens = split_symbols(bar)
            beats_each = beats_per_bar / len(tokens) if tokens else beats_per_bar
            for tok in tokens:
                if tok in ("%", "x"):
                    sym = last_chord
                else:
                    sym = _nashville_to_chord_symbol(tok, key=key, use_flats=use_flats)
                chords.append((sym, float(beats_each)))
                last_chord = sym
    else:
        tokens = split_symbols(sheet)
        last_chord = "C"
        for tok in tokens:
            if tok in ("%", "x"):
                sym = last_chord
            else:
                sym = _nashville_to_chord_symbol(tok, key=key, use_flats=use_flats)
            chords.append((sym, float(beats_per_bar)))
            last_chord = sym

    return ChordSequence(
        chords=chords,
        title=title,
        key=key,
        tempo=tempo,
        time_signature=time_signature,
    )


# ---------------------------------------------------------------------------
# Auto-detect parser
# ---------------------------------------------------------------------------


def parse_chord_sheet(
    sheet: str | ChordSheet,
    *,
    beats_per_bar: int | None = None,
    tempo: int = 120,
    title: str = "",
    key: str = "C",
    time_signature: tuple[int, int] | None = None,
) -> ChordSequence:
    """Auto-detect format and parse a chord sheet into ChordSequence.

    ``beats_per_bar`` defaults to the tune's time signature for an iReal URL, and to 4
    for the other formats. For the other formats, a ``time_signature`` sets the bar too (its
    numerator) and wins over ``beats_per_bar``; without one, a ``beats_per_bar`` of ``n`` reads
    as ``n/4``. An iReal URL keeps the tune's own signature.

    Detects:
    - iReal Pro URLs (starts with 'irealb://' or 'irealbook://')
    - ChordPro (contains '[' chord brackets AND text between them)
    - MusicGen-Chord format (contains ':' colons in chord symbols)
    - Roman numeral notation (tokens like I, ii, V7, bVII)
    - Nashville number system (tokens like 1, 2m7, 5, b7)
    - Plain text (everything else)

    >>> cs = parse_chord_sheet("| Dm7 | G7 | Cmaj7 |")
    >>> cs.symbols
    ['Dm7', 'G7', 'Cmaj7']

    >>> cs = parse_chord_sheet("[Am]Hello [G]world")
    >>> cs.symbols
    ['Am', 'G']
    """
    sheet = str(sheet).strip()

    if sheet.startswith(("irealb://", "irealbook://")):
        return parse_ireal_url(
            sheet, beats_per_bar=beats_per_bar
        )  # None: the tune's meter
    beats_per_bar = _DEFAULT_BEATS_PER_BAR if beats_per_bar is None else beats_per_bar
    time_signature, beats_per_bar = _resolve_time_signature(
        time_signature, beats_per_bar
    )

    if re.search(r"\[[A-G]", sheet) and re.search(r"\][^|[\]]+\[", sheet):
        return parse_chordpro(
            sheet,
            beats_per_bar=beats_per_bar,
            tempo=tempo,
            title=title,
            key=key,
            time_signature=time_signature,
        )

    if ":" in sheet and not "|" in sheet:
        return parse_musicgen_chord_format(
            sheet,
            beats_per_bar=beats_per_bar,
            tempo=tempo,
            title=title,
            key=key,
            time_signature=time_signature,
        )

    return parse_plain_text(
        sheet,
        beats_per_bar=beats_per_bar,
        tempo=tempo,
        title=title,
        key=key,
        time_signature=time_signature,
    )


# ---------------------------------------------------------------------------
# Register converters
# ---------------------------------------------------------------------------

converter.register(
    ChordSheet,
    ChordSequence,
    parse_chord_sheet,
    name="auto_detect",
    is_default=True,
)

converter.register(ChordSheet, ChordSequence, parse_plain_text, name="plain_text")

converter.register(ChordSheet, ChordSequence, parse_chordpro, name="chordpro")

converter.register(
    ChordSheet,
    ChordSequence,
    parse_musicgen_chord_format,
    name="musicgen_chord",
)

converter.register(ChordSheet, ChordSequence, parse_roman_numeral, name="roman_numeral")

converter.register(ChordSheet, ChordSequence, parse_nashville, name="nashville")

# Also register str -> ChordSequence for convenience: every parser by name, so
# ``chords_to_sequence(s, parser="chordpro")`` finds it (ChordSheet is a NewType of str)
converter.register(
    str, ChordSequence, parse_chord_sheet, name="auto_detect", is_default=True
)
for _name, _parser in (
    ("plain_text", parse_plain_text),
    ("chordpro", parse_chordpro),
    ("musicgen_chord", parse_musicgen_chord_format),
    ("roman_numeral", parse_roman_numeral),
    ("nashville", parse_nashville),
):
    converter.register(str, ChordSequence, _parser, name=_name)
del _name, _parser
