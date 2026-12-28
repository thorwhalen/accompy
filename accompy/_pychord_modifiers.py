"""Chords with modifiers (``C7(9,13)``, ``Cm9b5``, ``C7no5``) for the versions of pychord that
do not read them.

pychord 1.6 reads a chord as one of its table with modifiers after its name; 1.4 and 1.5
know the table only. pychord 1.6 needs Python 3.11, so this module goes when accompy stops
supporting Python 3.10.
"""

from __future__ import annotations

import re

_CHORD = re.compile(
    r"(?P<root>[A-G](?:b{1,2}|#{1,2})?)(?P<quality>.*?)(?:/(?P<bass>[A-G](?:b{0,2}|#{0,2})))?"
)
_ALTERED = r"[b#](?:5|9|11|13)"
_WORD = r"add[b#]?(?:2|4|6|9|11|13)|(?:no|omit)\d+"
#: A modifier written after a chord: ``(b9,#11)``, ``add9``, ``no5``, ``b5``.
_MODIFIER = re.compile(rf"\((?P<group>[^()]*)\)|{_WORD}|{_ALTERED}")
_IN_A_GROUP = re.compile(rf"{_WORD}|{_ALTERED}|9|11|13")


def modified_chord(symbol: str) -> list[int]:
    """The semitones above C of a chord of pychord's table with modifiers after its name,
    as pychord 1.6 reads it; a ValueError when it is not one.

    >>> modified_chord("C7(9,13)"), modified_chord("Am9b5/G")
    ([0, 4, 7, 10, 14, 21], [7, 9, 12, 15, 23])
    """
    from pychord import QualityManager
    from pychord.utils import note_to_val

    if not (match := _CHORD.fullmatch(symbol)):
        raise ValueError(f"Not a chord: {symbol}")
    table = {
        name: quality.intervals
        for name, quality in QualityManager().get_qualities().items()
    }
    table.setdefault("M", table[""])  # a name of the table since 1.6 only
    if not (splits := _splits(match["quality"], table)):
        raise ValueError(f"Unknown quality: {match['quality']}")

    # A name that is itself a shorter one with modifiers (13b9) is read as that: the #9 of
    # 13b9#9 is added to its b9, and does not replace it.
    def is_modified(name: str) -> bool:
        return any(
            set(_modified(table[shorter], own)) == set(table[name])
            for shorter, own in _splits(name, table)
        )

    name, modifiers = next((s for s in splits if not is_modified(s[0])), splits[0])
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
