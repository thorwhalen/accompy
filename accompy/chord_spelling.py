"""Chord symbols in the spelling each chord library reads.

Charts spell one chord many ways (``C^7``, ``CM7``, ``Cmaj7``, ``CΔ``), and each chord
library reads its own few: what it cannot read is an error, or, worse, another chord
(music21 takes ``Bb7`` for a B chord and ``B-7`` for a B flat one). :func:`chord_spellings`
rewrites a symbol into one standard spelling, then into a library's own, and adds simpler
spellings of the same chord to fall back on.

>>> chord_spellings("C^7"), chord_spellings("Eh7/Bb")
(['Cmaj7', 'Cmaj'], ['Em7b5/Bb', 'Edim/Bb'])
>>> chord_spellings("Bb-7", library="music21")
['B-m7', 'B-m']
"""

from __future__ import annotations

import re

_NO_CHORD = re.compile(r"(?:n|n\.?\s?c\.?|no\s?chord)?", re.IGNORECASE)

_CHORD = re.compile(
    r"(?P<root>[A-G][#b]?)(?P<quality>.*?)(?:/(?P<bass>[A-G][#b]?))?", re.DOTALL
)

#: How a quality starts -> its standard spelling, tried in order; the first that fits is
#: applied. What follows the match is kept.
_STANDARD_STARTS = tuple(
    (re.compile(pattern), standard)
    for pattern, standard in (
        (r"(?:hdim|ø|Ø|h(?![a-z]))7?", "m7b5"),
        (r"(?:°|º|o(?![a-z]))7", "dim7"),
        (r"(?:°|º|o(?![a-z]))", "dim"),
        (r"(?:\+|aug)(7|9)", r"\1#5"),
        (r"\+", "aug"),
        (r"(?:minor|min|mi|-|m(?!a(?!dd|ug)))", "m"),
        (r"7M", "maj7"),
    )
)
#: The major-seventh signs, after an optional minor ``m`` (``CmM7``).
_MAJOR_SIGN = re.compile(r"(m(?!a))?(?:Major|major|Maj|maj|Ma(?!dd)|ma(?!dd)|M|\^)")
_TRIANGLE = re.compile(r"(m(?!a))?[\u0394\u25b3\u2206]7?")

#: Rewrites anywhere in a quality, after its start is standard.
_STANDARD_PARTS = tuple(
    (re.compile(pattern), standard)
    for pattern, standard in (
        (r"(?<=\d)-(?=\d)", "b"),  # 7-5
        (r"(?<=\d)\+(?=\d)", "#"),  # 7+5
        (r"^7\+$", "7#5"),
        (r"^sus7$", "7sus4"),
        (r"sus$", "sus4"),
        (r"^(m?)(?:6/9|6add9)$", r"\g<1>69"),
        (r"^maj(6|69|add\d+)$", r"\1"),
    )
)

#: A library's own spelling of a standard quality it does not read, or misreads.
_LIBRARY_QUALITIES = {
    "pychord": {"maj7#5": "maj7+5", "7alt": "7#9#5", "add2": "2"},
    "music21": {
        "maj9": "M9",
        "maj13": "M13",
        "mmaj7": "mM7",
        "mmaj7add11": "mM7add11",
        "mmaj9": "minmaj9",
        "69": "6add9",
        "m69": "m6add9",
        "7alt": "7#9#5",
    },
    "mingus": {
        "mmaj7": "mM7",
        "maj7#5": "7+",
        "7sus4": "sus47",
    },
    "tonal": {"69": "6add9", "m69": "m6add9"},
}

#: The last part of a quality: an alteration, an addition, a suspension.
_LAST_PART = re.compile(r"(?:(?:add|no|omit)?[#b]?\d+|sus[24]?|alt|[^\w#])$")
#: Simpler chords that are not the quality with its last part dropped.
_SIMPLER = {"m7b5": "dim", "mmaj7": "m", "69": "6", "m69": "m6"}
_EXTENDED = re.compile(r"(m?(?:maj)?)(13|11|9)(sus4)?")
_LOWER_EXTENSION = {"13": "11", "11": "9", "9": "7"}
_ALTERED_SUS = re.compile(r"\d+[#b].*sus4")


def is_no_chord(symbol: str) -> bool:
    """Whether a chart's symbol says that no chord sounds.

    >>> [is_no_chord(symbol) for symbol in ("N.C.", "NC", "n", "", "C", "?")]
    [True, True, True, True, False, False]
    """
    return _NO_CHORD.fullmatch(symbol.strip()) is not None


def _standard_quality(quality: str) -> str:
    """A chord's quality in the standard spelling (``-7`` is ``m7``, ``^`` is ``maj``).

    >>> [_standard_quality(q) for q in ("-^7", "h7", "o7", "7(b9,#11)", "9sus", "+7", "min7")]
    ['mmaj7', 'm7b5', 'dim7', '7b9#11', '9sus4', '7#5', 'm7']
    """
    quality = quality.strip().removeprefix(":")  # "D:min", as MusicGen writes it
    if quality != "(b5)":  # the one alteration with nothing before it to join
        quality = re.sub(r"\((?!no|omit)([^()]*)\)", r"\1", quality)
    quality = re.sub(r"[,\s]", "", quality)
    for start, standard in _STANDARD_STARTS:
        match = start.match(quality)
        if match:
            quality = match.expand(standard) + quality[match.end() :]
            break
    quality = _TRIANGLE.sub(r"\g<1>maj7", quality, count=1)
    match = _MAJOR_SIGN.match(quality)
    if match:
        quality = (match.group(1) or "") + "maj" + quality[match.end() :]
    for part, standard in _STANDARD_PARTS:
        quality = part.sub(standard, quality)
    return quality


def _simpler_quality(quality: str) -> str:
    """The next simpler chord of a standard quality; ``""`` when there is none.

    >>> [_simpler_quality(q) for q in ("7b9#11", "7b9", "13sus4", "m7b5", "m7", "7", "m")]
    ['7b9', '7', '11sus4', 'dim', 'm', '', '']
    """
    if quality in _SIMPLER:
        return _SIMPLER[quality]
    if match := _EXTENDED.fullmatch(quality):
        family, extension, sus = match.groups()
        return family + _LOWER_EXTENSION[extension] + (sus or "")
    if _ALTERED_SUS.fullmatch(quality):
        return "7sus4"
    simpler = _LAST_PART.sub("", quality)
    return "" if simpler == quality else simpler


def chord_spellings(symbol: str, *, library: str | None = None) -> list[str]:
    """``symbol`` respelled for ``library``, the most faithful spelling first.

    The first is the whole chord; the others are simpler chords of the same family, for
    a library that does not know the whole one (``C13(b9)``: ``C13b9``, ``C13``, ...,
    ``C7``). A symbol that does not start with a note name comes back as it is.

    >>> chord_spellings("C-11"), chord_spellings("?")
    (['Cm11', 'Cm9', 'Cm7', 'Cm'], ['?'])
    >>> chord_spellings("D6/9"), chord_spellings("D6/9/A", library="tonal")
    (['D69', 'D6'], ['D6add9/A', 'D6/A'])
    """
    symbol = symbol.strip().replace("\u266f", "#").replace("\u266d", "b")
    match = _CHORD.fullmatch(symbol)
    if match is None:
        return [symbol]
    root, bass = match["root"], match["bass"] or ""
    if library == "music21":  # a "b" after the note is read as part of the quality
        root, bass = root.replace("b", "-"), bass.replace("b", "-")
    own = _LIBRARY_QUALITIES.get(library, {})
    end = f"/{bass}" if bass else ""
    quality = _standard_quality(match["quality"])
    spellings = [root + own.get(quality, quality) + end]
    while quality := _simpler_quality(quality):
        spellings.append(root + own.get(quality, quality) + end)
    return spellings
