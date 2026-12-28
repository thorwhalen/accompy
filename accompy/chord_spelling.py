"""Chord symbols in the spelling each chord library reads.

Charts spell one chord many ways (``C^7``, ``CM7``, ``C7M``, ``CΔ``), and each chord
library reads its own few: what it cannot read is an error, or, worse, another chord
(music21 takes ``Bb7`` for a B chord and ``B-7`` for a B flat one). :func:`chord_spellings`
gives the spellings to try for a symbol, in order: as it is written, unless the library is
known to misread it; in one standard spelling; then as simpler chords of the same family.

>>> chord_spellings("C^7"), chord_spellings("Eh7/Bb")
(['C^7', 'Cmaj7', 'C'], ['Eh7/Bb', 'Em7b5/Bb', 'Edim/Bb'])
>>> chord_spellings("Bb-7", library="music21")
['B-m7', 'B-m']
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Iterator

#: The symbol accompy writes where no chord sounds (:func:`is_no_chord` reads the others).
NO_CHORD = "N.C."

_NO_CHORD = re.compile(r"(?:n|n\.?\s?c\.?|no\s?chord)?", re.IGNORECASE)
_CHORD = re.compile(
    r"(?P<root>[A-G][#b]?)(?P<quality>.*?)(?:/(?P<bass>[A-G][#b]?))?", re.DOTALL
)

#: What a quality is made of, tried in this order at each point of it. (A ``-`` or ``+``
#: that starts one is a minor or augmented triad; further on it is a flat or a sharp.)
_TOKEN = re.compile(
    r"""
    (?P<gap> [\s,:()/]+ )
    | (?P<half> hdim7? | [øØ]7? | h(?![a-z])7? )
    | (?P<dim> dim(?!5) | [°º] | o(?![a-z]) )
    | (?P<add> add(?P<add_sign>[#b]?)(?P<add_degree>\d+) )
    | (?P<alt> alt )
    | (?P<sus> sus(?P<sus_degree>[24]?) )
    | (?P<major> [Mm][Aa][Jj](?:or|OR)? | [Mm][Aa](?![DdUu]) | M(?![Ii]) | \^ )
    | (?P<triangle> [\u0394\u25b3\u2206]7? )
    | (?P<minor> [Mm][Ii][Nn](?:or|OR)? | [Mm][Ii] | m )
    | (?P<aug> aug )
    | (?P<sign> dim | [#b+-] | )(?P<degree> 1[13] | [2-79] )(?P<after> [+#b-](?!\d) )?
    """,
    re.VERBOSE,
)
_SIGNS = {"+": "#", "-": "b", "dim": "b"}

#: A library's own spelling of a standard quality it does not read, or misreads.
_LIBRARY_QUALITIES = {
    "pychord": {"maj7#5": "maj7+5", "7alt": "7#9#5"},
    "music21": {
        "maj9": "M9",
        "maj11": "M11",
        "maj13": "M13",
        "mmaj7": "mM7",
        "mmaj9": "minmaj9",
        "69": "6add9",
        "m69": "m6add9",
        "7alt": "7#9#5",
    },
    "mingus": {"mmaj7": "mM7", "maj7#5": "7+", "7sus4": "sus47"},
    "tonal": {"69": "6add9", "m69": "m6add9"},
}

#: The libraries that read what is altered in a suspended chord after the ``sus`` only
#: (``7sus4b9``, where the standard spelling is ``7b9sus4``).
_ALTERED_AFTER_SUS = {"pychord", "music21"}

#: The qualities a library reads as another chord than the one written.
_MISREAD_QUALITIES = {
    "pychord": re.compile(r".*/\d.*"),  # a number after a slash is an octave to it
    "music21": re.compile(r"-.*|(?:m|min)?6/?9.*|1[13][b#].*|8.*"),
    "mingus": re.compile(r".*7\+5?|m?6/9"),
}


#: The roots tonal has no name for: it takes the ``b`` of ``Cb7`` for a part of the quality.
_LIBRARY_ROOTS = {"tonal": {"Cb": "B", "B#": "C", "E#": "F", "Fb": "E"}}

#: The solfege roots. ``Faug`` is a chord on F, though, and ``Do7`` one on D (``o7``), where
#: ``Dom7`` and ``Do9`` are chords on C.
_SOLFEGE_ROOT = re.compile(
    r"DO|FA(?!UG|DD|LT)|Fa(?!ug|dd|lt)|R[eE]|M[iI]|Sol|SOL|L[aA]|S[iI]|Do(?!mit)"
    r"(?= [0-9]| ?[A-Za-z\u00f8^+-]|#(?!(?:9|11)(?!sus))|7M|7sus|7alt|(?:5|69?|9|1[13])(?![0-9]))"
)
_SOLFEGE = {
    "Do": "C",
    "Re": "D",
    "Mi": "E",
    "Fa": "F",
    "Sol": "G",
    "La": "A",
    "Si": "B",
}
_LETTER_OF = {**_SOLFEGE, **{name.upper(): note for name, note in _SOLFEGE.items()}}
_SOLFEGE_BASS = re.compile(rf"/({'|'.join(_LETTER_OF)})(?=[#b]?$)")


def _is_misread(quality: str, library: str | None) -> bool:
    """Whether ``library`` reads ``quality`` as another chord than the one written.

    >>> _is_misread("m7b5", "tonal"), _is_misread("-7b5", "tonal")
    (False, True)
    """
    if library == "tonal":  # it drops the alterations of what is not in its table
        from tonal.notes import chord_quality

        return quality not in chord_quality
    misread = _MISREAD_QUALITIES.get(library)
    return misread is not None and misread.fullmatch(quality) is not None


def _spelled_for(quality: _Quality, library: str | None) -> str:
    """``quality`` as ``library`` spells it.

    >>> quality = _read_quality("7sus(b9)")
    >>> _spelled_for(quality, "pychord"), _spelled_for(quality, None)
    ('7sus4b9', '7b9sus4')
    """
    standard = str(quality)
    own = _LIBRARY_QUALITIES.get(library, {})
    if standard in own:
        return own[standard]
    if library in _ALTERED_AFTER_SUS and quality.sus and quality.extension:
        altered = "".join(quality.altered)
        plain = replace(quality, altered=(), added=())
        return f"{plain}{altered}{''.join(quality.added)}"
    return standard


def is_no_chord(symbol: str) -> bool:
    """Whether a chart's symbol says that no chord sounds.

    >>> [is_no_chord(symbol) for symbol in ("N.C.", "(NC)", "n", "", "C", "?")]
    [True, True, True, True, False, False]
    """
    return _NO_CHORD.fullmatch(symbol.strip(" ()")) is not None


@dataclass(frozen=True)
class _Quality:
    """What a chord's quality says: its triad, and what is stacked on it or changed."""

    triad: str = ""  # "" (major), "m", "dim", "aug"
    major: bool = False  # a major seventh
    extension: int = 0  # 6, 7, 9, 11 or 13; 69 is a sixth with a ninth
    altered: tuple = ()  # "b9", "#5", "alt"
    sus: str = ""
    added: tuple = ()  # "add9"

    def __str__(self):
        """The standard spelling (``m7b5``, ``maj9``, ``7b9sus4``, ``madd9``)."""
        extension = str(self.extension or "")
        altered = "".join(self.altered)
        if altered and not extension:
            altered = f"({altered})"  # C(#5) is not C# with a fifth
        major = "maj" if self.major and extension else ""
        return self.triad + major + extension + altered + self.sus + "".join(self.added)

    def simpler(self) -> _Quality | None:
        """The next simpler chord of the same family; None for a plain triad."""
        if self.added:
            return replace(self, added=self.added[:-1])
        fifths = tuple(a for a in self.altered if a in ("b5", "#5"))
        to_ninth = tuple(a for a in self.altered if a[1:] not in ("11", "13"))
        if fifths != self.altered and 7 < self.extension < 69:
            if self.extension > 9 or to_ninth != fifths:
                return replace(self, extension=7)  # 13b9 has no natural ninth, 13 has
        if to_ninth != self.altered:
            return replace(self, altered=to_ninth)
        if fifths != self.altered:
            return replace(self, altered=fifths)
        if self.extension > 7:
            lower = {69: 6, 13: 11, 11: 9, 9: 7}[self.extension]
            return replace(self, extension=lower)
        if self.triad == "m" and "b5" in fifths:
            return _Quality("dim")
        if self.altered:
            return replace(self, altered=())
        if self.extension:
            return replace(self, extension=0, major=False)
        if self.sus and self.triad:  # sus4#5
            return replace(self, triad="")
        if self.sus or self.triad == "aug":
            return _Quality()
        return None


def _simpler_chords(quality: _Quality) -> Iterator[_Quality]:
    """``quality``, then simpler and simpler chords of its family.

    >>> [str(q) for q in _simpler_chords(_read_quality("9#11"))]
    ['9#11', '7#11', '9', '7', '']
    """
    while quality:
        yield quality
        simpler = quality.simpler()
        if simpler and quality.extension == simpler.extension == 9:
            yield replace(quality, extension=7)  # what is altered says more than the 9
        quality = simpler


def _read_quality(text: str) -> _Quality:
    """What a chord's quality says, up to the first thing that means nothing here.

    >>> [str(_read_quality(q)) for q in ("-^7", "h7", "o7", "7(b9)", "9sus", "+7", "7M(9)")]
    ['mmaj7', 'm7b5', 'dim7', '7b9', '9sus4', '7#5', 'maj9']
    >>> [str(_read_quality(q)) for q in ("(#5)", "(9)", "7(13)", "7(4)", "6/9", "m7(5-)")]
    ['aug', 'add9', '13', '7sus4', '69', 'm7b5']
    """
    text = text.strip().removeprefix(":")  # "D:min", as MusicGen writes it
    triad, at = {"-": ("m", 1), "+": ("aug", 1)}.get(text[:1], ("", 0))
    major, sus, grouped = False, "", False
    natural, altered, added = [], [], []
    while at < len(text) and (match := _TOKEN.match(text, at)):
        at = match.end()
        if match["gap"]:
            grouped = grouped or bool(set("(/") & set(match["gap"]))
        elif match["half"]:
            triad = "m"
            altered.append("b5")
            natural.append(7)
        elif match["dim"]:
            triad = "dim"
        elif match["add"]:
            degree = {"2": "9", "4": "11"}.get(match["add_degree"], match["add_degree"])
            added.append(f"add{match['add_sign']}{degree}")
        elif match["alt"]:
            altered.append("alt")
        elif match["sus"]:
            sus = "sus" + (match["sus_degree"] or "4")
        elif match["major"]:
            major = True
        elif match["triangle"]:
            major = True
            natural.append(7)
        elif match["minor"]:
            triad = "m"
        elif match["aug"]:
            triad = "aug"
        else:
            degree, sign = int(match["degree"]), match["sign"] or match["after"]
            if degree == 7:
                natural.append(7)
                major = major or match["sign"] == "#"
                if match["after"] in ("+", "#"):
                    altered.append("#5")
            elif sign:
                altered.append(_SIGNS.get(sign, sign) + str(degree))
            elif degree > 7 and grouped and max(natural, default=0) < 6:
                added.append(f"add{degree}")  # C(9) has no seventh, C9 has one
            else:
                natural.append(degree)
    return _stacked(triad, major, sus, natural, altered, added)


def _stacked(triad, major, sus, natural, altered, added) -> _Quality:
    """The quality whose parts were read, each put where it belongs in the stack."""
    if natural == [5] and not triad:
        return _Quality(sus="5")  # a power chord
    if 2 in natural:
        added.append("add9")
    if 4 in natural and triad == "m":
        added.append("add11")
    elif 4 in natural:
        sus = sus or "sus4"
    if sus and triad == "m":
        triad = ""  # what is suspended is the third
    stack = {degree for degree in natural if degree >= 6}
    if "alt" in altered:
        stack.add(7)
    if 6 in stack and next(d for d in natural if d >= 6) == 6 and 7 not in stack:
        extension = 69 if 9 in stack else 6
        if 11 in stack:
            added.append("add11")
    else:
        extension = max(stack, default=0)
    if triad == "aug" and extension:
        triad, altered = "", ["#5", *altered]
    elif not (triad or extension) and altered == ["#5"]:
        triad, altered = "aug", []
    elif triad == "m" and not extension and altered == ["b5"]:
        triad, altered = "dim", []
    return _Quality(
        triad,
        major and extension not in (0, 6, 69),
        extension,
        tuple(dict.fromkeys(altered)),
        sus,
        tuple(dict.fromkeys(added)),
    )


def chord_spellings(symbol: str, *, library: str | None = None) -> list[str]:
    """The spellings of ``symbol`` to try on ``library``, the most faithful first.

    The last ones are simpler chords of the same family, for a library that does not know
    the whole one. A symbol that does not start with a note name comes back as it is.

    >>> chord_spellings("C-11"), chord_spellings("?")
    (['C-11', 'Cm11', 'Cm9', 'Cm7', 'Cm'], ['?'])
    >>> chord_spellings("D6/9"), chord_spellings("D6/9/A", library="tonal")
    (['D6/9', 'D69', 'D6', 'D'], ['D6add9/A', 'D6/A', 'D/A'])
    >>> chord_spellings("Cb7", library="tonal"), chord_spellings("Fa#m/Mi")
    (['B7', 'B'], ['F#m/E'])
    """
    symbol = symbol.strip().replace("\u266f", "#").replace("\u266d", "b")
    if solfege := _SOLFEGE_ROOT.match(symbol):
        symbol = _LETTER_OF[solfege[0]] + symbol[solfege.end() :]
    symbol = _SOLFEGE_BASS.sub(lambda bass: "/" + _LETTER_OF[bass[1]], symbol)
    match = _CHORD.fullmatch(symbol)
    if match is None:
        return [symbol]
    root, written, bass = match["root"], match["quality"], match["bass"] or ""
    if library == "music21":  # a "b" after the note is read as part of the quality
        root, bass = root.replace("b", "-"), bass.replace("b", "-")
    roots = _LIBRARY_ROOTS.get(library, {})
    root, bass = roots.get(root, root), roots.get(bass, bass)
    own = _LIBRARY_QUALITIES.get(library, {})
    qualities = [] if _is_misread(written, library) else [written]
    read = _read_quality(unicodedata.normalize("NFKC", written))  # C\u2077 is C7
    for quality in _simpler_chords(read):
        standard = str(quality)
        if standard in own or not _is_misread(standard, library):
            qualities.append(_spelled_for(quality, library))
    end = f"/{bass}" if bass else ""
    return [root + quality + end for quality in dict.fromkeys(qualities)]
