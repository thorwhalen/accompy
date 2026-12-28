"""
MIDI event generation (stateless, iterator-based).

This module provides event-based MIDI generation that separates event creation
from file writing, enabling both batch file creation and future real-time streaming.

Key functions:
- generate_midi_events: Pure function that yields MIDI events
- events_to_midi_file: Side-effect function that writes events to a file
"""

from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path
from typing import Collection, Iterator, Sequence, Optional, Iterable, Mapping

from ..base import Score, AccompanimentConfig, MidiEvent
from ..chord_spelling import is_no_chord
from ..patterns.dataclasses import DrumPattern, BassPattern, CompingPattern

#: The text event that marks the end of a chart whose last beats are silent, since a MIDI
#: file otherwise ends with its last note.
END_MARK = "end"


def generate_midi_events(
    score: Score,
    config: AccompanimentConfig,
    *,
    pattern_source,  # PatternSource protocol
    chord_resolver,  # ChordResolver protocol
) -> Iterator[MidiEvent]:
    """
    Generate MIDI events from score.

    Yields events in time order. Does NOT write files.
    This enables real-time streaming or batch file creation.

    Args:
        score: Musical score with chord progression
        config: Accompaniment configuration
        pattern_source: Source providing patterns (must have get_patterns method)
        chord_resolver: Function to convert chord symbols to MIDI notes

    Yields:
        MidiEvent objects in chronological order

    Example:
        >>> from accompy.base import Score, AccompanimentConfig
        >>> from accompy.patterns import get_patterns
        >>> from accompy.chord_resolution import chord_to_notes
        >>> score = Score.from_string("| C | Am | F | G |")
        >>> config = AccompanimentConfig()
        >>> events = generate_midi_events(score, config,
        ...     pattern_source=type('PS', (), {'get_patterns': get_patterns})(),
        ...     chord_resolver=chord_to_notes)
        >>> first_event = next(events)  # doctest: +SKIP
    """
    drum_pattern, bass_pattern, comp_pattern = select_patterns(
        _style_patterns(pattern_source, config.style), score.time_signature[0]
    )
    beats_per_bar = score.time_signature[0]

    # Generate events for each repeat
    for repeat in range(config.repeats):
        current_beat = repeat * len(score.measures) * beats_per_bar

        for measure in score.measures:
            spans = bar_chord_spans(beats_per_bar, len(measure))

            for chord_symbol, (offset, beats_per_chord) in zip(measure, spans):
                chord_start = current_beat + offset

                if is_no_chord(chord_symbol):
                    continue

                # Get chord notes
                try:
                    notes = list(chord_resolver(chord_symbol))
                except Exception:
                    notes = fallback_chord_notes(chord_symbol)

                yield from _chord_events(
                    notes,
                    drum_pattern,
                    bass_pattern,
                    comp_pattern,
                    start_beat=chord_start,
                    duration=beats_per_chord,
                    instruments=config.instruments,
                    volumes=config.volumes,
                )

            current_beat += beats_per_bar


def ends_silent(score: Score) -> bool:
    """Whether no chord sounds at the end of ``score``.

    >>> ends_silent(Score([["C"], []])), ends_silent(Score([["C", "N.C."]]))
    (True, True)
    >>> ends_silent(Score([[], ["C"]])), ends_silent(Score([]))
    (False, False)
    """
    if not score.measures:
        return False
    last = score.measures[-1]
    return not last or is_no_chord(last[-1])


def bar_chord_spans(beats_per_bar: int, n_chords: int) -> list[tuple[float, float]]:
    """``(offset, duration)`` in beats of each of ``n_chords`` chords sharing one bar.

    The bar is always filled: with fewer chords than beats, the beats are split evenly and
    the remainder goes to the first chords (3 chords in 4/4 get 2, 1 and 1 beats); with more
    chords than beats, each gets ``beats_per_bar / n_chords`` beats.

    >>> bar_chord_spans(4, 2)
    [(0, 2), (2, 2)]
    >>> bar_chord_spans(4, 3)
    [(0, 2), (2, 1), (3, 1)]
    >>> bar_chord_spans(4, 5)[1]
    (0.8, 0.8)
    >>> bar_chord_spans(4, 0)
    []
    """
    if n_chords <= 0:
        return []
    if n_chords > beats_per_bar:
        each = beats_per_bar / n_chords
        return [(i * each, each) for i in range(n_chords)]
    base, extra = divmod(beats_per_bar, n_chords)
    spans, offset = [], 0
    for i in range(n_chords):
        duration = base + (1 if i < extra else 0)
        spans.append((offset, duration))
        offset += duration
    return spans


#: The notes used when the chord resolver cannot read a symbol: a major triad on C3,
#: moved to the symbol's root when it has a readable one (see :func:`fallback_chord_notes`).
FALLBACK_CHORD_NOTES = (48, 52, 55)

#: The minor triad's third, in semitones above the root (the major third is 4).
_MINOR_THIRD = 3


def fallback_chord_notes(symbol: str) -> list[int]:
    """What the renderer plays for a symbol its resolver cannot read: a triad on its root.

    The root is the leading note name, in either case and with ``#``/``b`` or ``♯``/``♭``
    (``C``, ``F#``, ``B♭``, ``eb``); without one, the triad is on C. The triad is major
    unless the symbol says minor (``-``, ``m``, ``min``, not ``maj``): ``E#m`` plays F minor.

    >>> fallback_chord_notes("G#13(b9)"), fallback_chord_notes("?")
    ([56, 60, 63], [48, 52, 55])
    >>> fallback_chord_notes("E#-7"), fallback_chord_notes("E#maj7")
    ([53, 56, 60], [53, 57, 60])
    """
    from ..util import _NOTE_TO_SEMITONE

    match = re.match(r"([A-Ga-g])([#b\u266f\u266d]?)", symbol)
    if not match:
        return list(FALLBACK_CHORD_NOTES)
    name = match.group(1).upper() + match.group(2).replace("\u266f", "#").replace(
        "\u266d", "b"
    )
    shift = _NOTE_TO_SEMITONE.get(name, 0)
    root, third, fifth = FALLBACK_CHORD_NOTES
    if _says_minor(symbol[match.end() :]):
        third = root + _MINOR_THIRD
    return [n + shift for n in (root, third, fifth)]


def _says_minor(quality: str) -> bool:
    """Whether the part of a chord symbol after its root names a minor chord."""
    return quality.startswith("-") or (
        quality.startswith("m") and not quality.startswith("maj")
    )


def _style_patterns(pattern_source, style: str) -> dict:
    """The ``{"drums", "bass", "comp"}`` pattern lists ``pattern_source`` has for ``style``."""
    try:
        return pattern_source.get_patterns(style)
    except AttributeError:
        # Fallback for simple dict/function interface
        return (
            pattern_source(style)
            if callable(pattern_source)
            else pattern_source.get(style, {})
        )


def style_time_signature(pattern_source, style: str) -> tuple[int, int]:
    """The meter a style implies: its first drum pattern's beats per bar over 4, else 4/4.

    >>> from accompy.patterns import get_pattern_registry
    >>> style_time_signature(get_pattern_registry(), "waltz")
    (3, 4)
    >>> style_time_signature(get_pattern_registry(), "swing")
    (4, 4)
    """
    drums = _style_patterns(pattern_source, style).get("drums") or []
    beats = getattr(drums[0], "beats_per_bar", None) if drums else None
    return (beats or 4, 4)


def select_patterns(patterns: Mapping, beats_per_bar: int) -> tuple:
    """The ``(drum, bass, comp)`` patterns the renderer plays from a style's pattern lists.

    The drum pattern is the first one whose ``beats_per_bar`` matches (else the first);
    bass and comping take the first of their list. A missing one is ``None``.

    >>> from accompy.patterns import get_patterns
    >>> [p.name for p in select_patterns(get_patterns("swing"), 4)]
    ['swing_basic', 'walking', 'swing_comp']
    """
    bass_patterns = patterns.get("bass", [])
    comp_patterns = patterns.get("comp", [])
    return (
        _select_pattern(patterns.get("drums", []), beats_per_bar),
        bass_patterns[0] if bass_patterns else None,
        comp_patterns[0] if comp_patterns else None,
    )


def chord_events(
    chord_notes: Sequence[int],
    *,
    style: str = "swing",
    start_beat: float = 0,
    duration: float = 4,
    beats_per_bar: int = 4,
    instruments: Optional[Mapping[str, bool]] = None,
    volumes: Optional[Mapping[str, float]] = None,
    pattern_source=None,
) -> list[MidiEvent]:
    """The drum, bass and piano events ``style`` plays over one chord.

    This is one step of :func:`generate_midi_events`, which calls it for every chord of
    a score: ``chord_notes`` are the chord's MIDI notes, root first (what a chord
    resolver returns), ``start_beat`` where the chord starts and ``duration`` how many
    beats it lasts. It reads no tempo and keeps no state between chords.

    >>> [(e.time, e.channel, e.note) for e in chord_events([48, 52, 55], style="rock",
    ...     duration=1)]  # doctest: +NORMALIZE_WHITESPACE
    [(0, 9, 36), (0, 9, 42), (0.5, 9, 42), (0, 0, 36), (0, 1, 60), (0, 1, 64),
     (0, 1, 67)]
    """
    if pattern_source is None:
        from ..patterns import get_pattern_registry

        pattern_source = get_pattern_registry()
    defaults = AccompanimentConfig()
    return list(
        _chord_events(
            list(chord_notes),
            *select_patterns(_style_patterns(pattern_source, style), beats_per_bar),
            start_beat=start_beat,
            duration=duration,
            instruments=defaults.instruments if instruments is None else instruments,
            volumes=defaults.volumes if volumes is None else volumes,
        )
    )


def _chord_events(
    notes: Sequence[int],
    drum_pattern,
    bass_pattern,
    comp_pattern,
    *,
    start_beat: float,
    duration: float,
    instruments: Mapping[str, bool],
    volumes: Mapping[str, float],
) -> Iterator[MidiEvent]:
    root = notes[0] if notes else 48

    if instruments.get("drums", True) and drum_pattern:
        yield from _drum_events(
            drum_pattern, start_beat, duration, volumes.get("drums", 0.8)
        )

    if instruments.get("bass", True) and bass_pattern:
        yield from _bass_events(
            bass_pattern, start_beat, duration, root, notes, volumes.get("bass", 0.9)
        )

    if instruments.get("piano", True):
        yield from _comp_events(
            comp_pattern, start_beat, duration, notes, volumes.get("piano", 0.7)
        )


def _select_pattern(patterns: list, beats_per_bar: int):
    """Select a pattern matching the time signature, or use the first one."""
    if not patterns:
        return None
    # Try to find a matching pattern
    for pattern in patterns:
        if hasattr(pattern, "beats_per_bar") and pattern.beats_per_bar == beats_per_bar:
            return pattern
    # Default to first pattern
    return patterns[0]


def _drum_events(
    pattern: DrumPattern, start_beat: float, duration: float, volume: float
) -> Iterator[MidiEvent]:
    """Generate drum MIDI events."""
    channel = 9  # MIDI drum channel
    for hit in pattern.hits:
        if hit.beat < duration:
            yield MidiEvent(
                time=start_beat + hit.beat,
                channel=channel,
                note=hit.drum,
                velocity=int(hit.velocity * volume),
                duration=0.25,  # Short drum hits
            )


def _bass_events(
    pattern: BassPattern,
    start_beat: float,
    duration: float,
    root: int,
    chord_notes: list[int],
    volume: float,
) -> Iterator[MidiEvent]:
    """Generate bass MIDI events."""
    channel = 0  # Bass channel

    for note in pattern.notes:
        if note.beat >= duration:
            continue

        pitch = bass_pitch(root, chord_notes, note.pitch_offset)
        vel = int(note.velocity * volume)
        dur = min(note.duration, max(0.0, duration - note.beat))
        if dur <= 0:
            continue

        yield MidiEvent(
            time=start_beat + note.beat,
            channel=channel,
            note=pitch,
            velocity=vel,
            duration=dur,
        )


def _comp_events(
    pattern: Optional[CompingPattern],
    start_beat: float,
    duration: float,
    chord_notes: list[int],
    volume: float,
) -> Iterator[MidiEvent]:
    """Generate piano/comping MIDI events."""
    channel = 1  # Piano channel

    notes = comp_voicing(chord_notes)

    if pattern is None or not pattern.hits:
        # Default: block chords on each beat
        velocity = int(90 * volume)
        for i in range(min(int(duration), 4)):
            for note in notes:
                yield MidiEvent(
                    time=start_beat + i,
                    channel=channel,
                    note=note,
                    velocity=velocity,
                    duration=0.9,
                )
        return

    # Use pattern
    for hit_beat, hit_duration, hit_velocity in pattern.hits:
        if hit_beat >= duration:
            continue
        dur = min(hit_duration, max(0.0, duration - hit_beat))
        if dur <= 0:
            continue

        velocity = int(hit_velocity * volume)
        for note in notes:
            yield MidiEvent(
                time=start_beat + hit_beat,
                channel=channel,
                note=note,
                velocity=velocity,
                duration=dur,
            )


def comp_voicing(chord_notes: Sequence[int]) -> list[int]:
    """The notes the piano plays for a chord: its first four notes moved into C4-B4.

    A chord with no notes is voiced as a C major triad.

    >>> comp_voicing([50, 53, 57, 60, 64]), comp_voicing([])
    ([62, 65, 69, 60], [60, 64, 67])
    """
    return [(n % 12) + 60 for n in chord_notes[:4]] if chord_notes else [60, 64, 67]


def bass_pitch(root: int, chord_notes: Sequence[int], pitch_offset: int) -> int:
    """The bass note a pattern's ``pitch_offset`` plays over a chord.

    The chord's root is moved to C2-B2, then the offset is resolved against the chord
    (:func:`resolve_pitch_offset`), so a pattern's "3rd" follows the chord's quality.

    >>> bass_pitch(57, [57, 60, 64], 4), bass_pitch(48, [48, 52, 55], 4)
    (48, 40)
    """
    bass_root = (root % 12) + 36
    return bass_root + resolve_pitch_offset(
        root_pc=bass_root % 12,
        chord_pcs=pitch_classes(chord_notes),
        target_offset=pitch_offset,
    )


def pitch_classes(notes: Iterable[int]) -> tuple[int, ...]:
    """Return unique pitch classes (0-11) as a tuple."""
    return tuple(sorted({n % 12 for n in notes}))


def resolve_pitch_offset(
    *, root_pc: int, chord_pcs: Collection[int], target_offset: int
) -> int:
    """
    Resolve a pitch offset against a chord.

    The patterns use semitone offsets (0=root, 7=5th, etc.). When an offset
    represents a chord tone which varies by quality (e.g. 3rd), we prefer a
    matching chord tone from `chord_pcs`.

    Examples:
        For a minor chord, a pattern might request offset 4 ("3rd"); this
        function will choose 3 if the chord contains a minor 3rd.
    """
    if not chord_pcs:
        return target_offset

    chord_intervals = tuple(sorted(((pc - root_pc) % 12) for pc in chord_pcs))
    if target_offset in chord_intervals:
        return target_offset

    # Special case: major vs minor 3rd
    if target_offset in (3, 4):
        if 3 in chord_intervals:
            return 3
        if 4 in chord_intervals:
            return 4

    return target_offset


def events_to_midi_file(
    events: Sequence[MidiEvent],
    path: Path,
    tempo: int,
    time_signature: tuple[int, int] = (4, 4),
    *,
    end_beat: Optional[float] = None,
) -> Path:
    """
    Write MIDI events to a MIDI file.

    Args:
        events: Sequence of MIDI events (must be subscriptable, not just iterable)
        path: Output file path
        tempo: Tempo in BPM
        time_signature: Time signature (numerator, denominator)
        end_beat: Where the music ends, for one that ends in silence (default: with
            its last note)

    Returns:
        Path to the created MIDI file

    Note:
        Requires midiutil: pip install midiutil
    """
    from midiutil import MIDIFile

    # Determine number of tracks
    channels_used = {event.channel for event in events}
    num_tracks = len(channels_used)

    if num_tracks == 0:
        # Create empty MIDI file
        num_tracks = 1

    midi = MIDIFile(num_tracks)

    # Create channel to track mapping
    channel_to_track = {ch: idx for idx, ch in enumerate(sorted(channels_used))}

    # Set up tracks
    for channel, track in channel_to_track.items():
        midi.addTempo(track, 0, tempo)
        midi.addTimeSignature(
            track, 0, time_signature[0], int(math.log2(time_signature[1])), 24
        )  # midiutil wants the denominator as a power of two

        # Set program (instrument) for the track
        if channel == 9:
            # Drums (channel 9) - no program change needed
            midi.addTrackName(track, 0, "Drums")
        elif channel == 0:
            midi.addTrackName(track, 0, "Bass")
            midi.addProgramChange(track, channel, 0, 33)  # Acoustic Bass
        elif channel == 1:
            midi.addTrackName(track, 0, "Piano")
            midi.addProgramChange(track, channel, 0, 0)  # Acoustic Grand Piano
        else:
            midi.addTrackName(track, 0, f"Track {channel}")

    # Add all events
    for event in events:
        track = channel_to_track.get(event.channel, 0)
        midi.addNote(
            track, event.channel, event.note, event.time, event.duration, event.velocity
        )

    if end_beat is not None:
        if not channels_used:  # else the tempo is written with the instruments
            midi.addTempo(0, 0, tempo)
        midi.addText(0, end_beat, END_MARK)

    # Write to file
    with open(path, "wb") as f:
        midi.writeFile(f)

    return path


def generate_builtin_midi(
    score: Score,
    config: AccompanimentConfig,
    *,
    pattern_source,
    chord_resolver,
) -> Path:
    """
    Generate a MIDI file using the built-in renderer.

    This is a convenience function that combines event generation and file writing.

    Args:
        score: Musical score
        config: Configuration
        pattern_source: Pattern provider
        chord_resolver: Chord resolution function

    Returns:
        Path to the generated MIDI file
    """
    # Generate events
    events = list(
        generate_midi_events(
            score, config, pattern_source=pattern_source, chord_resolver=chord_resolver
        )
    )

    # Write to temp file
    midi_path = Path(tempfile.mktemp(suffix=".mid"))
    beats = config.repeats * len(score.measures) * score.time_signature[0]
    events_to_midi_file(
        events,
        midi_path,
        config.tempo,
        score.time_signature,
        end_beat=beats if ends_silent(score) else None,
    )

    return midi_path


def generate_events(
    chords,
    *,
    style: str = "swing",
    repeats: int = 1,
    time_signature: Optional[tuple[int, int]] = None,
    instruments: Optional[Mapping[str, bool]] = None,
    volumes: Optional[Mapping[str, float]] = None,
    pattern_source=None,
    chord_resolver=None,
) -> list[MidiEvent]:
    """The note events the builtin backend plays for ``chords``, without writing a file.

    ``chords`` is anything :func:`accompy.ensure_score` accepts (a chord string, an iReal
    URL, measures, chord symbols, ``(chord, beats)`` pairs, a Score);
    ``time_signature`` applies to the forms that do not carry one (default: the style's,
    see :func:`style_time_signature`: 3/4 for ``waltz``, else 4/4). Times and durations
    are in beats: the events do not depend on tempo. ``repeats`` defaults to 1, as in
    :func:`accompy.generate_accompaniment`.

    >>> events = generate_events("| C | G |", style="bossa")
    >>> events[0]
    MidiEvent(time=0, channel=9, note=37, velocity=56, duration=0.25)
    >>> max(e.time for e in events) < 8
    True
    """
    from ..base import ensure_score
    from ..chord_resolution import get_chord_resolver
    from ..patterns import get_pattern_registry

    registry = get_pattern_registry() if pattern_source is None else pattern_source
    if time_signature is None:
        time_signature = style_time_signature(registry, style)
    score = ensure_score(chords, time_signature=time_signature)
    overrides = {
        k: dict(v)
        for k, v in (("instruments", instruments), ("volumes", volumes))
        if v is not None
    }
    config = AccompanimentConfig(style=style, repeats=repeats, **overrides)
    return list(
        generate_midi_events(
            score,
            config,
            pattern_source=registry,
            chord_resolver=(
                get_chord_resolver() if chord_resolver is None else chord_resolver
            ),
        )
    )
