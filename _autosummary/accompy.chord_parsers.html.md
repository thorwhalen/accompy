# accompy.chord_parsers

Chord sheet parsers — convert various text formats to ChordSequence.

Registered converters: ChordSheet -> ChordSequence

Supported formats:

- Plain text: “C Am F G” or “| Dm7 | G7 | Cmaj7 

  ```
  |
  ```

  ”
- iReal Pro URLs: “irealb://…”
- ChordPro: “[C]lyrics [Am]more lyrics”
- MusicGen-Chord format: “C D:min G:7 C” (space-separated bars)

Each parser is registered in the global converter registry so you can do:

```default
from accompy.wips.types import convert, ChordSheet, ChordSequence
cs = convert(ChordSheet("| Dm7 | G7 | Cmaj7 |"), ChordSequence)
```

### Functions

| [`check_time_signature`](#accompy.chord_parsers.check_time_signature)(time_signature)               | `(beats, unit)` from `(3, 4)`, `[3, 4]` or `"3/4"`; ValueError for anything else.   |
|-----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`parse_chord_sheet`](#accompy.chord_parsers.parse_chord_sheet)(sheet, \*[, beats_per_bar, ...]) | Auto-detect format and parse a chord sheet into ChordSequence.                      |
| [`parse_chordpro`](#accompy.chord_parsers.parse_chordpro)(sheet, \*[, beats_per_bar, ...])    | Parse ChordPro format into a ChordSequence, keeping the section structure.          |
| [`parse_ireal_url`](#accompy.chord_parsers.parse_ireal_url)(url, \*[, beats_per_bar])          | Parse an iReal Pro URL into a ChordSequence; a bar's chords share it evenly.        |
| [`parse_musicgen_chord_format`](#accompy.chord_parsers.parse_musicgen_chord_format)(sheet, \*[, ...])      | Parse MusicGen-Chord text format into ChordSequence.                                |
| [`parse_nashville`](#accompy.chord_parsers.parse_nashville)(sheet, \*[, key, ...])             | Parse Nashville number system notation into a ChordSequence.                        |
| [`parse_plain_text`](#accompy.chord_parsers.parse_plain_text)(sheet, \*[, beats_per_bar, ...])  | Parse a plain-text chord sheet into a ChordSequence.                                |
| [`parse_roman_numeral`](#accompy.chord_parsers.parse_roman_numeral)(sheet, \*[, key, ...])         | Parse Roman numeral notation into a ChordSequence.                                  |

### accompy.chord_parsers.check_time_signature(time_signature)

`(beats, unit)` from `(3, 4)`, `[3, 4]` or `"3/4"`; ValueError for anything else.

```pycon
>>> check_time_signature("3/4"), check_time_signature([6, 8])
((3, 4), (6, 8))
>>> check_time_signature((0, 4))
Traceback (most recent call last):
...
ValueError: time_signature must be (beats, unit) of positive ints or "beats/unit", not (0, 4)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### accompy.chord_parsers.parse_chord_sheet(sheet, `*`, beats_per_bar=None, tempo=120, title='', key='C', time_signature=None)

Auto-detect format and parse a chord sheet into ChordSequence.

`beats_per_bar` defaults to the tune’s time signature for an iReal URL, and to 4
for the other formats. For the other formats, a `time_signature` sets the bar too (its
numerator) and wins over `beats_per_bar`; without one, a `beats_per_bar` of `n` reads
as `n/4`. An iReal URL keeps the tune’s own signature.

Detects:

- iReal Pro URLs (starts with ‘irealb://’ or ‘irealbook://’)
- ChordPro (contains ‘[’ chord brackets AND text between them)
- MusicGen-Chord format (contains ‘:’ colons in chord symbols)
- Roman numeral notation (tokens like I, ii, V7, bVII)
- Nashville number system (tokens like 1, 2m7, 5, b7)
- Plain text (everything else)

```pycon
>>> cs = parse_chord_sheet("| Dm7 | G7 | Cmaj7 |")
>>> cs.symbols
['Dm7', 'G7', 'Cmaj7']
```

```pycon
>>> cs = parse_chord_sheet("[Am]Hello [G]world")
>>> cs.symbols
['Am', 'G']
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_chordpro(sheet, `*`, beats_per_bar=4, tempo=120, title='', key='C', time_signature=None)

Parse ChordPro format into a ChordSequence, keeping the section structure.

ChordPro embeds chords in brackets within lyrics:
“[Am]Hello [G]world [C]”

Extracts the chord symbols, one per bar by default. Sections come from the
`{start_of_verse}` / `{soc}` / `{start_of_bridge: label}` directives
(and `{comment: Chorus}`) or a bare `[Chorus]` line; they land in
`ChordSequence.sections` as `(label, start, stop)` ranges over the chords.

```pycon
>>> cs = parse_chordpro("[Am]Hello [G]world [C]")
>>> cs.symbols
['Am', 'G', 'C']
>>> cs = parse_chordpro("{sov}\n[Am]la [G]la\n{eov}\n[Chorus]\n[C]sing [F]out")
>>> cs.sections
[('Verse', 0, 2), ('Chorus', 2, 4)]
```

A `time_signature` sets the bar (as in [`parse_plain_text()`](#accompy.chord_parsers.parse_plain_text)) and is kept:

```pycon
>>> cs = parse_chordpro("[C]la [G]la", time_signature=(3, 4))
>>> cs.durations, cs.time_signature
([3.0, 3.0], (3, 4))
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_ireal_url(url, `*`, beats_per_bar=None)

Parse an iReal Pro URL into a ChordSequence; a bar’s chords share it evenly.

Decoding is [`accompy.ireal.decode_ireal_url()`](accompy.ireal.html.md#accompy.ireal.decode_ireal_url); the first tune with chords is
used. Bars last `beats_per_bar` beats, by default the tune’s time-signature
numerator. Raises `ValueError` when no tune has chords.

```pycon
>>> cs = parse_ireal_url("irealbook://Blues=Me=Swing=F=n=[T34F7 |Bb7 Bo7 Z")
>>> cs.chords, cs.time_signature
([('F7', 3.0), ('Bb7', 1.5), ('Bo7', 1.5)], (3, 4))
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_musicgen_chord_format(sheet, `*`, beats_per_bar=4, tempo=120, title='', key='C', time_signature=None)

Parse MusicGen-Chord text format into ChordSequence.

MusicGen-Chord uses space-separated bars with colon for quality:
“C D:min G:7 C” means C | Dm | G7 | C

Within a bar, comma separates chords:
“C:maj,G:maj E:min,A:min” means C G | Em Am

```pycon
>>> cs = parse_musicgen_chord_format("C D:min G:7 C")
>>> cs.symbols
['C', 'D:min', 'G:7', 'C']
>>> cs.durations
[4.0, 4.0, 4.0, 4.0]
```

```pycon
>>> cs = parse_musicgen_chord_format("C:maj,G:maj E:min")
>>> len(cs)
3
```

A comma inside the parentheses of a symbol is a part of it:

```pycon
>>> parse_musicgen_chord_format("Dm7(9,11),G:7 C").symbols
['Dm7(9,11)', 'G:7', 'C']
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_nashville(sheet, `*`, key='C', beats_per_bar=4, tempo=120, title='', time_signature=None)

Parse Nashville number system notation into a ChordSequence.

Nashville numbers use scale degree numbers instead of note names:

- “1 4 5 1” in C = C F G C
- Quality suffixes: “2m7 5 1maj7”
- Accidentals: “b7” = flat seventh scale degree
- Bar lines supported: “| 2m7 | 5 | 1maj7 

  ```
  |
  ```

  ”

```pycon
>>> cs = parse_nashville("| 2m7 | 5 | 1maj7 |", key="C")
>>> cs.symbols
['Dm7', 'G', 'Cmaj7']
```

```pycon
>>> cs = parse_nashville("1 4 5 1", key="G")
>>> cs.symbols
['G', 'C', 'D', 'G']
```

```pycon
>>> cs = parse_nashville("| 2m7 | 57 | 1maj7 |", key="Bb")
>>> cs.symbols
['Cm7', 'F7', 'Bbmaj7']
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_plain_text(sheet, `*`, beats_per_bar=4, tempo=120, title='', key='C', time_signature=None)

Parse a plain-text chord sheet into a ChordSequence.

Supports:

- Bar-line format: “| C | Am | F | G 

  ```
  |
  ```

  ”
- Multi-chord bars: “| C Am | F G 

  ```
  |
  ```

  ”
- Space-separated: “C Am F G”
- Repeat markers: “%” repeats previous chord/bar
- Silent bars: “| C | N.C. | F 

  ```
  |
  ```

  ”

An empty bar (`| C | | F |`) is ignored, as it is in `||` and at a line break.

```pycon
>>> cs = parse_plain_text("| Dm7 | G7 | Cmaj7 |")
>>> cs.symbols
['Dm7', 'G7', 'Cmaj7']
>>> cs.durations
[4.0, 4.0, 4.0]
```

```pycon
>>> cs = parse_plain_text("| C Am | F G |")
>>> cs.symbols
['C', 'Am', 'F', 'G']
>>> cs.durations
[2.0, 2.0, 2.0, 2.0]
```

```pycon
>>> cs = parse_plain_text("C Am F G")
>>> len(cs)
4
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)

### accompy.chord_parsers.parse_roman_numeral(sheet, `*`, key='C', beats_per_bar=4, tempo=120, title='', time_signature=None)

Parse Roman numeral notation into a ChordSequence.

Supports:

- Upper case for major: I, IV, V
- Lower case for minor: ii, vi, iii
- Quality suffixes: ii7, V7, Imaj7, viidim, viio, iim7b5
- Accidentals: bVII, #IV
- Bar lines: “| ii7 | V7 | Imaj7 

  ```
  |
  ```

  ”
- Space-separated: “I IV V I”

```pycon
>>> cs = parse_roman_numeral("| ii7 | V7 | Imaj7 |", key="C")
>>> cs.symbols
['Dm7', 'G7', 'Cmaj7']
```

```pycon
>>> cs = parse_roman_numeral("I IV V I", key="G")
>>> cs.symbols
['G', 'C', 'D', 'G']
```

```pycon
>>> cs = parse_roman_numeral("| ii7 | V7 | Imaj7 |", key="F")
>>> cs.symbols
['Gm7', 'C7', 'Fmaj7']
```

* **Return type:**
  [`ChordSequence`](accompy.converters.html.md#accompy.converters.ChordSequence)
