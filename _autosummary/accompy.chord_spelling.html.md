# accompy.chord_spelling

Chord symbols in the spelling each chord library reads.

Charts spell one chord many ways (`C^7`, `CM7`, `C7M`, `CΔ`), and each chord
library reads its own few: what it cannot read is an error, or, worse, another chord
(music21 takes `Bb7` for a B chord and `B-7` for a B flat one). [`chord_spellings()`](#accompy.chord_spelling.chord_spellings)
gives the spellings to try for a symbol, in order: as it is written, unless the library is
known to misread it; in one standard spelling; then as simpler chords of the same family.

```pycon
>>> chord_spellings("C^7"), chord_spellings("Eh7/Bb")
(['C^7', 'Cmaj7', 'C'], ['Eh7/Bb', 'Em7b5/Bb', 'Edim/Bb'])
>>> chord_spellings("Bb-7", library="music21")
['B-m7', 'B-m']
```

### Module Attributes

| [`NO_CHORD`](#accompy.chord_spelling.NO_CHORD)   | The symbol accompy writes where no chord sounds ([`is_no_chord()`](#accompy.chord_spelling.is_no_chord) reads the others).   |
|-------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`chord_spellings`](#accompy.chord_spelling.chord_spellings)(symbol, \*[, library])   | The spellings of `symbol` to try on `library`, the most faithful first.   |
|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`is_no_chord`](#accompy.chord_spelling.is_no_chord)(symbol)                      | Whether a chart's symbol says that no chord sounds.                       |

### accompy.chord_spelling.NO_CHORD *= 'N.C.'*

The symbol accompy writes where no chord sounds ([`is_no_chord()`](#accompy.chord_spelling.is_no_chord) reads the others).

### accompy.chord_spelling.chord_spellings(symbol, `*`, library=None)

The spellings of `symbol` to try on `library`, the most faithful first.

The last ones are simpler chords of the same family, for a library that does not know
the whole one. A symbol that does not start with a note name comes back as it is.

```pycon
>>> chord_spellings("C-11"), chord_spellings("?")
(['C-11', 'Cm11', 'Cm9', 'Cm7', 'Cm'], ['?'])
>>> chord_spellings("D6/9"), chord_spellings("D6/9/A", library="tonal")
(['D6/9', 'D69', 'D6', 'D'], ['D6add9/A', 'D6/A', 'D/A'])
>>> chord_spellings("Cb7", library="tonal"), chord_spellings("Fa#m/Mi")
(['B7', 'B'], ['F#m/E'])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### accompy.chord_spelling.is_no_chord(symbol)

Whether a chart’s symbol says that no chord sounds.

```pycon
>>> [is_no_chord(symbol) for symbol in ("N.C.", "(NC)", "n", "", "C", "?")]
[True, True, True, True, False, False]
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)
