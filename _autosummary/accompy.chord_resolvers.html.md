# accompy.chord_resolvers

Chord resolvers — convert chord symbols to MIDI note numbers.

Registered converters: ChordSequence -> NoteSequence

Multiple backends, each wrapping a different music theory library:

- pychord: lightweight, good coverage of standard chord types
- music21: comprehensive, heavyweight, handles edge cases well
- mingus: pure Python music theory, no C dependencies
- tonal: the existing accompy dependency (thorwhalen/tonal)

Each resolver is a function: chord_symbol (str) -> list[int] (MIDI notes), and reads what
its library reads. We also provide converters that operate on whole ChordSequences: they
give each library the symbol in its own spelling ([`accompy.chord_spelling`](accompy.chord_spelling.html.md#module-accompy.chord_spelling)), and leave
the beats of a no-chord symbol (`N.C.`) silent.

### Module Attributes

| [`CHORD_RESOLVERS`](#accompy.chord_resolvers.CHORD_RESOLVERS)   | Resolver name -> its function.   |
|--------------------------------------------------------------------|----------------------------------|

### Functions

| [`chordseq_to_noteseq_mingus`](#accompy.chord_resolvers.chordseq_to_noteseq_mingus)(cs)                  | Convert ChordSequence to NoteSequence using mingus.                       |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`chordseq_to_noteseq_music21`](#accompy.chord_resolvers.chordseq_to_noteseq_music21)(cs)                 | Convert ChordSequence to NoteSequence using music21.                      |
| [`chordseq_to_noteseq_pychord`](#accompy.chord_resolvers.chordseq_to_noteseq_pychord)(cs)                 | Convert ChordSequence to NoteSequence using pychord.                      |
| [`chordseq_to_noteseq_tonal`](#accompy.chord_resolvers.chordseq_to_noteseq_tonal)(cs)                   | Convert ChordSequence to NoteSequence using tonal.                        |
| [`reads_as_written`](#accompy.chord_resolvers.reads_as_written)(symbol[, name])                | Whether the library plays `symbol` the same with no respelling.           |
| [`resolve_chord`](#accompy.chord_resolvers.resolve_chord)(symbol[, name])                   | The MIDI notes of a chart's `symbol`, read by the resolver called `name`. |
| [`resolve_with_mingus`](#accompy.chord_resolvers.resolve_with_mingus)(symbol, \*[, root_octave])  | Resolve a chord symbol to MIDI notes using mingus.                        |
| [`resolve_with_music21`](#accompy.chord_resolvers.resolve_with_music21)(symbol, \*[, root_octave]) | Resolve a chord symbol to MIDI notes using music21.                       |
| [`resolve_with_pychord`](#accompy.chord_resolvers.resolve_with_pychord)(symbol, \*[, root_octave]) | Resolve a chord symbol to MIDI notes using pychord.                       |
| [`resolve_with_tonal`](#accompy.chord_resolvers.resolve_with_tonal)(symbol, \*[, transpose])     | Resolve a chord symbol to MIDI notes using the tonal package.             |

### accompy.chord_resolvers.CHORD_RESOLVERS *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/typing.html#typing.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)]]]* *= {'mingus': <function resolve_with_mingus>, 'music21': <function resolve_with_music21>, 'pychord': <function resolve_with_pychord>, 'tonal': <function resolve_with_tonal>}*

Resolver name -> its function. The names are also the libraries’ in `chord_spelling`.

### accompy.chord_resolvers.chordseq_to_noteseq_mingus(cs)

Convert ChordSequence to NoteSequence using mingus.

* **Return type:**
  [`NoteSequence`](accompy.converters.html.md#accompy.converters.NoteSequence)

### accompy.chord_resolvers.chordseq_to_noteseq_music21(cs)

Convert ChordSequence to NoteSequence using music21.

* **Return type:**
  [`NoteSequence`](accompy.converters.html.md#accompy.converters.NoteSequence)

### accompy.chord_resolvers.chordseq_to_noteseq_pychord(cs)

Convert ChordSequence to NoteSequence using pychord.

* **Return type:**
  [`NoteSequence`](accompy.converters.html.md#accompy.converters.NoteSequence)

### accompy.chord_resolvers.chordseq_to_noteseq_tonal(cs)

Convert ChordSequence to NoteSequence using tonal.

* **Return type:**
  [`NoteSequence`](accompy.converters.html.md#accompy.converters.NoteSequence)

### accompy.chord_resolvers.reads_as_written(symbol, name='pychord')

Whether the library plays `symbol` the same with no respelling.

```pycon
>>> reads_as_written("Cmaj7"), reads_as_written("C^7"), reads_as_written("N.C.")
(True, False, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### accompy.chord_resolvers.resolve_chord(symbol, name='pychord')

The MIDI notes of a chart’s `symbol`, read by the resolver called `name`.

The symbol may be in any chart’s spelling. `N.C.` and its like give no notes; a
symbol the library cannot read gives a simpler chord, or a triad on its root.

```pycon
>>> resolve_chord("C^7"), resolve_chord("Eh7"), resolve_chord("N.C.")
([48, 52, 55, 59], [52, 55, 58, 62], [])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### accompy.chord_resolvers.resolve_with_mingus(symbol, `*`, root_octave=3)

Resolve a chord symbol to MIDI notes using mingus.

```pycon
>>> resolve_with_mingus("Cmaj7")
[36, 40, 43, 47]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### accompy.chord_resolvers.resolve_with_music21(symbol, `*`, root_octave=3)

Resolve a chord symbol to MIDI notes using music21.

Handles the widest range of chord types including altered chords.

```pycon
>>> resolve_with_music21("Cmaj7")
[48, 52, 55, 59]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### accompy.chord_resolvers.resolve_with_pychord(symbol, `*`, root_octave=3)

Resolve a chord symbol to MIDI notes using pychord.

```pycon
>>> resolve_with_pychord("Cmaj7")
[48, 52, 55, 59]
>>> resolve_with_pychord("Am")
[57, 60, 64]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### accompy.chord_resolvers.resolve_with_tonal(symbol, `*`, transpose=-12)

Resolve a chord symbol to MIDI notes using the tonal package.

This is accompy’s existing default resolver.

```pycon
>>> resolve_with_tonal("Cmaj7")
[48, 52, 55, 59]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]
