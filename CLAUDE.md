# accompy — AI Agent Instructions

## What This Project Is

accompy generates backing track audio from chord charts (like a scriptable iReal Pro). Input: chord progressions as strings, Score objects, iReal URLs, or tuples. Output: multi-instrument audio (drums, bass, piano) in styles like swing, bossa, rock, ballad, funk, latin, waltz, blues.

**Version**: 0.3.x (alpha — breaking changes possible; the exact version lives in
pyproject.toml and bumps automatically on every merge, so it is not repeated here)
**Python**: 3.10+

## Key Entry Points

- `accompy.generate_accompaniment()` — the main API
- `accompy.Score` / `accompy.ensure_score()` — unified chord representation
- `accompy.verify_and_setup()` — setup wizard
- `accompy.pipeline` — type-centric converter pipeline (ChordSheet → Audio)
- `accompy.patterns` — PatternRegistry (MutableMapping) for drum/bass/comp patterns
- `accompy.rhythmic_skeletons` — duration-only measure patterns (resolve, apply, register)
- `accompy.pipeline.rhythm_to_midi()` / `rhythm_to_audio()` — skeleton-based chord rendering
- `accompy.generate_events()` / `chord_events()` — note events without audio (the surface the TS twin in `ts/` mirrors)

## Architecture Overview

```
chord input → Score → pattern application → MIDI events → audio synthesis
                        ↑                      ↑              ↑
                   patterns/              renderers/      synthesis/
                   (registry)             (midi.py)       (fluidsynth.py)
```

**Key patterns**: Protocol-oriented (PEP 544), Registry (MutableMapping), Event-based MIDI (yield MidiEvent), Dependency Injection via AccompanimentConfig, Strategy for chord resolvers and synthesis backends.

### Module Map

| Module | Responsibility |
|--------|---------------|
| `base.py` | Score, ChordEvent, AccompanimentConfig, MidiEvent, ensure_score() |
| `main.py` | generate_accompaniment(), MMA integration, play_audio() |
| `patterns/` | PatternRegistry, DrumPattern/BassPattern/CompingPattern, builtin styles |
| `renderers/midi.py` | Event-based MIDI generation from patterns + chords |
| `synthesis/fluidsynth.py` | FluidSynth backend: MIDI → WAV/MP3/FLAC |
| `protocols.py` | ChordResolver, PatternSource, AudioRenderer, SynthesizerBackend |
| `chord_resolution.py` | Pluggable chord-to-notes of the built-in engine (tonal by default, music21) |
| `_pychord_modifiers.py` | Reads `C7(9,13)` and the like for pychord before 1.6 (goes with Python 3.10) |
| `chord_spelling.py` | The spellings to try for a symbol, per chord library (its `tonal` part has a TS twin, `ts/src/spelling.ts`) |
| `converters.py` | Pipeline types: ChordSequence, NoteSequence, MidiData, AudioData |
| `rhythmic_skeletons.py` | Duration-only measure patterns: resolve, apply, register skeletons |
| `pipeline.py` | High-level: chords_to_sequence/notes/midi/audio, rhythm_to_midi/audio |
| `util.py` | Chord parsing, normalization, iReal URL parsing (on top of `ireal.py`) |
| `ireal.py` | iReal Pro URL decoding (`irealb://`, `irealbook://`): unscrambling, bar flattening |
| `setup_utils.py` | verify_and_setup(), diagnose_issues(), SoundFont management |
| `tools.py` | MMA tools, variation generation |
| `_fixtures.py` | Golden cases (`fixtures/cases.json`) shared with the TS twin: runner + recorder (`python -m accompy._fixtures`) |
| `_codegen.py` | Writes Python tables to `ts/src/data.generated.ts` (`python -m accompy._codegen`) |
| `ts/` | npm `accompy`: TypeScript twin of chart → note events (no audio); vitest runs the same golden cases |

## Documentation

**Read `misc/docs/docs_guide.md` first** — it indexes all documentation with synopses so you can decide what's relevant to your task. Key docs include architecture decisions, refactoring plans, pattern system details, tool compatibility notes, and research on accompaniment systems.

## System Dependencies

accompy needs external (non-Python) dependencies:
- **FluidSynth** — audio synthesis (`brew install fluid-synth` / `apt install fluidsynth`)
- **SoundFont** — instrument samples (~200MB, e.g. MuseScore General)
- **MMA** (optional) — Musical MIDI Accompaniment for professional grooves

Use `accompy.verify_and_setup(interactive=True)` to check/install these.

## Testing

```bash
python -m pytest tests/ -v
```

Tests mock audio rendering (no FluidSynth needed). Test files:
- `test_core.py` — chord normalization, parsing, Score, MIDI, config
- `test_patterns.py` — pattern structures, validation, built-in patterns
- `test_audio_production.py` — full audio workflows, all styles
- `test_converters.py` — converter pipeline
- `test_types.py` — pipeline type validation
- `test_pipeline.py` — high-level API
- `test_rendering.py`, `test_new_renderers.py` — renderer behavior
- `test_rhythmic_skeletons.py` — duration-only measure patterns
- `test_roman_nashville.py` — roman-numeral / Nashville chord input
- `test_data_access.py` — data access helpers
- `test_twin.py` — golden cases shared with the TS twin, and the generated TS tables being current
- `test_wips_converters.py`, `test_wips_pipeline.py`, `test_wips_types.py` —
  work-in-progress surfaces (kept green but the APIs they pin may still move)

(Counts are deliberately not listed — they drift with every test added.)

## Development Rules

1. **Run tests after changes**: `python -m pytest tests/ -v` — all tests must pass
2. **Maintain backward compatibility** during v0.x while architecture stabilizes
3. **Follow existing patterns**: protocols for extensibility, registry for patterns, event iterators for MIDI
4. **Check `misc/docs/dev_plan_2026_01_05.md`** before major refactoring — it has detailed phase-by-phase instructions
5. **Two backends**: "builtin" (pure Python patterns) and "mma" (MMA external tool). Both must work.
6. **TypeScript twin**: a change to a twin function or table changes `ts/` too. Regenerate with `python -m accompy._codegen` and `python -m accompy._fixtures`, review the cases diff, then `cd ts && npm test`. Keep Python quirks in the twin; fix them in Python first.
7. **Chord input flexibility**: any change must preserve support for strings, Score, tuples, and iReal URLs
