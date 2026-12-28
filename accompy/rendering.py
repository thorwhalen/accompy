"""
High-quality chord rendering pipeline — from chord charts to audio, optionally AI-enhanced.

Collapses the multi-step workflow of rendering MIDI audio and enhancing it via
AI music generation (e.g. Suno) into a single ``render_chords()`` call.

Pipeline::

    chords + params → ChordSequence → MIDI audio (WAV) → AI-enhanced audio (MP3)

Quick start::

    >>> from accompy.rendering import render_chords
    >>> path = render_chords("| Dm7 | G7 | C^7 |")  # doctest: +SKIP

With AI enhancement (opt-in, a paid call; requires ``arioso`` and Suno API key)::

    >>> path = render_chords(  # doctest: +SKIP
    ...     "| Dm7 | G7 | C^7 |",
    ...     ai_enhance=True,
    ...     genre="jazz",
    ...     instruments=["piano", "upright bass", "brushes"],
    ... )

Batch rendering::

    >>> paths = render_chords_batch([  # doctest: +SKIP
    ...     dict(chords="| Dm7 | G7 | C^7 |", genre="jazz"),
    ...     dict(chords="| Dm7 | G7 | C^7 |", genre="lofi chill hop"),
    ... ], bpm=100, ai_enhance=True)
"""

from __future__ import annotations

import hashlib
import inspect
import re
import tempfile
import warnings
from collections.abc import MutableMapping
from functools import partial
from pathlib import Path
from typing import Callable, Iterable, Union


# ---------------------------------------------------------------------------
# Store helpers
# ---------------------------------------------------------------------------


def _default_store(kind: str) -> MutableMapping:
    """Create a ``dol.Files``-backed store under the accompy artifacts dir."""
    from dol import Files
    from .data_access import get_artifact_dir

    rootdir = str(get_artifact_dir(kind))
    Path(rootdir).mkdir(parents=True, exist_ok=True)
    return Files(rootdir)


def _get_audio_path(store: MutableMapping, key: str) -> str:
    """Get the filesystem path for an artifact in a store.

    Uses ``store._id_of_key`` when available (dol.Files).  Falls back to
    writing the bytes to a temp file.
    """
    if hasattr(store, "_id_of_key"):
        return store._id_of_key(key)
    # Fallback: write to a temp file
    suffix = Path(key).suffix or ".wav"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.write(store[key])
    tmp.close()
    return tmp.name


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def _compute_n_loops(
    one_pass_beats: float,
    bpm: int,
    *,
    n_loops: int | None = None,
    max_seconds: float | None = None,
) -> int:
    """Compute how many times to loop the chord progression.

    Args:
        one_pass_beats: Total beats in a single pass of the progression.
        bpm: Tempo in beats per minute.
        n_loops: Explicit loop count (takes priority).
        max_seconds: Target maximum duration. If neither ``n_loops`` nor
            ``max_seconds`` is given, defaults to 210 seconds (3.5 min).

    Returns:
        Number of loops (minimum 1).

    >>> _compute_n_loops(16, 100, n_loops=5)
    5
    >>> _compute_n_loops(16, 100, max_seconds=100)
    10
    >>> _compute_n_loops(16, 100)
    21
    """
    if n_loops is not None:
        return max(1, n_loops)
    if max_seconds is None:
        max_seconds = 210.0
    one_pass_seconds = one_pass_beats * 60.0 / bpm
    if one_pass_seconds <= 0:
        return 1
    return max(1, int(max_seconds / one_pass_seconds))


def _format_instruments(instruments: list[str]) -> str:
    """Format an instrument list with Oxford comma.

    >>> _format_instruments(["piano"])
    'piano'
    >>> _format_instruments(["piano", "bass"])
    'piano and bass'
    >>> _format_instruments(["piano", "bass", "drums"])
    'piano, bass, and drums'
    """
    if len(instruments) == 0:
        return ""
    if len(instruments) == 1:
        return instruments[0]
    if len(instruments) == 2:
        return f"{instruments[0]} and {instruments[1]}"
    return ", ".join(instruments[:-1]) + f", and {instruments[-1]}"


def _build_prompt(
    prompt_template: str,
    genre: str,
    instruments: list[str],
) -> str:
    """Format the prompt template with genre and instruments.

    >>> _build_prompt("{genre} backing track with {instruments}", "jazz", ["piano", "bass", "drums"])
    'jazz backing track with piano, bass, and drums'
    """
    return prompt_template.format(
        genre=genre,
        instruments=_format_instruments(instruments),
    )


def _stable(value):
    """``value`` as something whose ``repr`` is the same in every process (no addresses)."""
    if value is None or isinstance(value, (str, bytes, int, float)):
        return value
    if isinstance(value, (list, tuple)):
        return tuple(_stable(v) for v in value)
    if isinstance(value, dict):
        return sorted((str(k), _stable(v)) for k, v in value.items())
    if callable(value):
        return _callable_id(value)
    return str(value) if isinstance(value, Path) else type(value).__qualname__


def _instance_state(obj):
    """An object's attributes, stably (``None`` when it keeps none)."""
    return _stable(getattr(obj, "__dict__", None))


def _callable_id(fn: Callable | None):
    """A name for a custom step, stable across processes, for the cache keys.

    ``None`` stays ``None``; a ``functools.partial`` includes its arguments; a lambda its
    line. Two closures from the same factory still share a name (their captured values are
    not seen), nor are an object argument's contents (only its type): pass a partial of plain
    values, or your own store, for those.

    >>> _callable_id(len)
    'builtins.len'
    >>> from functools import partial
    >>> _callable_id(partial(int, base=2))
    ('builtins.int', (), [('base', 2)])
    """
    if fn is None:
        return None
    if isinstance(fn, partial):
        return (_callable_id(fn.func), _stable(fn.args), _stable(fn.keywords))
    if inspect.ismethod(fn):  # a bound method: its object's settings count
        return (_callable_id(fn.__func__), _instance_state(fn.__self__))
    named = fn if hasattr(fn, "__qualname__") else type(fn)
    name = f"{named.__module__}.{named.__qualname__}"
    if not hasattr(fn, "__qualname__"):  # a callable instance
        return (name, _instance_state(fn))
    code = getattr(fn, "__code__", None)
    if code is not None and "<lambda>" in name:
        name += f":{code.co_firstlineno}"
    return name


def _non_default_enhancement(**settings) -> dict:
    """The enhancement settings that differ from ``render_chords``'s defaults."""
    defaults = inspect.signature(render_chords).parameters
    return {  # an explicit None is a setting too: keep it apart from "not set"
        k: "None" if v is None else v
        for k, v in settings.items()
        if (k not in defaults and v is not None)
        or (k in defaults and v != defaults[k].default)
    }


def _make_artifact_key(
    chords_repr: str,
    *,
    bpm: int,
    transpose: int,
    skeleton: str | tuple,
    n_loops: int,
    genre: str = "",
    instruments: list[str] | None = None,
    suffix: str = ".wav",
    time_signature: tuple[int, int] | None = None,
    settings: dict | None = None,
) -> str:
    """Generate a deterministic, human-readable artifact key.

    A ``time_signature`` other than 4/4 (or ``None``) is part of the key, so a chart
    counted in 3/4 never reuses a 4/4 render; 4/4 keys are unchanged. A tuple
    ``skeleton`` and the non-default ``settings`` (resolver, soundfont, sample rate...) are
    hashed into the key too, so two different ones never share a render; with the
    defaults the keys are unchanged.

    >>> k = _make_artifact_key("Dm7|G7|C^7", bpm=100, transpose=0, skeleton="whole_note", n_loops=5)
    >>> k.endswith(".wav")
    True
    >>> "100bpm" in k
    True
    >>> a = _make_artifact_key("C", bpm=100, transpose=0, skeleton=(1.5, 1.5, 1), n_loops=1)
    >>> b = _make_artifact_key("C", bpm=100, transpose=0, skeleton=(2, 2), n_loops=1)
    >>> a != b
    True
    >>> c = _make_artifact_key("C", bpm=100, transpose=0, skeleton="x", n_loops=1, settings={"sr": 22050})
    >>> c != _make_artifact_key("C", bpm=100, transpose=0, skeleton="x", n_loops=1)
    True
    """
    chords_hash = hashlib.sha256(chords_repr.encode()).hexdigest()[:8]
    skel_name = skeleton if isinstance(skeleton, str) else "custom"
    parts = [chords_hash, f"{bpm}bpm", skel_name, f"{n_loops}x"]
    extras = {k: v for k, v in (settings or {}).items() if v is not None}
    if not isinstance(skeleton, str):
        from .rhythmic_skeletons import resolve_skeleton

        extras["skeleton"] = tuple(float(d) for d in resolve_skeleton(skeleton))
    if extras:  # repr of sorted items: stable for the plain values these hold
        digest = hashlib.sha256(repr(sorted(extras.items())).encode()).hexdigest()[:8]
        parts.append(f"s{digest}")
    if time_signature is not None and tuple(time_signature) != (4, 4):
        parts.append("ts{}-{}".format(*time_signature))
    if transpose:
        parts.append(f"t{transpose:+d}")
    if genre:
        safe_genre = genre.replace(" ", "-").replace(",", "")[:30]
        parts.append(f"__{safe_genre}")
    if instruments:
        safe_instr = "-".join(i.replace(" ", "_") for i in instruments)[:40]
        parts.append(safe_instr)
    return "_".join(parts) + suffix


#: The symbols that every version of pychord, the default resolver, has played alike. (On
#: a sharp or flat root 1.4 and 1.5 put some notes an octave lower than the others.)
_SETTLED_SYMBOL = re.compile(r"[A-G](m|7|m7|maj7)?")


def _notes_played(cs, resolver: str | None) -> str | None:
    """What a render's key says of the notes and beats ``resolver`` gives for a chart.

    How a chord symbol is read depends on accompy's spellings and on the version of the
    chord library. With the notes in the key, a render of other notes is not reused.
    A chart of settled symbols that the default resolver reads gives ``None``: it keeps
    the key it always had. A resolver of the caller's is asked about one pass of the
    chart, so what it changes in later loops only is not seen.
    """
    from .chord_resolvers import chordseq_to_noteseq_pychord
    from .converters import ChordSequence, NoteSequence, converter

    to_notes = converter.get(ChordSequence, NoteSequence, resolver)
    if (
        resolver is None
        and to_notes is chordseq_to_noteseq_pychord
        and all(_SETTLED_SYMBOL.fullmatch(symbol) for symbol, _ in cs.chords)
    ):
        return None
    read = to_notes(cs)
    return repr(getattr(read, "notes", read))


def _ensure_chord_sequence(
    chords, *, bpm: int = 100, time_signature: tuple[int, int] | None = None
):
    """Coerce any supported chord input to a ChordSequence with the given bpm.

    Accepts:
    - ``str``: chord string (``"| C | Am | F | G |"``) or iReal URL
    - ``ChordSequence``: returned with bpm overridden
    - ``Score``: converted via ``to_chord_sequence``
    - ``list[tuple[str, float]]``: chord-duration pairs

    ``time_signature`` sets the bar length of a chart that has none of its own (a string,
    a list); a Score, an iReal URL or a ChordSequence keeps its own unless one is given,
    and a ChordSequence keeps its durations, since they are already in beats.

    >>> _ensure_chord_sequence("| C | G Am |", time_signature=(3, 4)).chords
    [('C', 3.0), ('G', 1.5), ('Am', 1.5)]
    """
    from dataclasses import replace

    from .converters import ChordSequence
    from .base import Score, ensure_score

    if isinstance(chords, ChordSequence):
        return ChordSequence(
            chords=chords.chords,
            title=chords.title,
            key=chords.key,
            tempo=bpm,
            time_signature=time_signature or chords.time_signature,
        )
    if isinstance(chords, str) and chords.strip().startswith(
        ("irealbook://", "irealb://")
    ):
        chords = Score.from_ireal_url(chords.strip())
    if isinstance(chords, Score):
        if time_signature is not None:
            chords = replace(chords, time_signature=time_signature)
        return chords.to_chord_sequence(tempo=bpm)
    if _is_beat_pairs(chords):  # beats are already beats: no regrouping into bars
        for sym, beats in chords:
            if isinstance(beats, bool) or beats < 0:
                raise ValueError(
                    f"a chord lasts 0 beats or more, not {beats!r} ({sym!r})"
                )
        return ChordSequence(
            chords=[(sym, float(beats)) for sym, beats in chords],
            tempo=bpm,
            time_signature=_check_signature(time_signature)
            if time_signature
            else (4, 4),
        )
    time_signature = time_signature or (4, 4)
    if isinstance(chords, str):
        from .pipeline import chords_to_sequence

        return chords_to_sequence(
            chords.strip(), tempo=bpm, time_signature=time_signature
        )
    # Try as anything ensure_score can handle (tuples, lists, etc.)
    score = ensure_score(chords, time_signature=time_signature)
    return score.to_chord_sequence(tempo=bpm)


def _check_signature(time_signature) -> tuple[int, int]:
    """``(beats, unit)`` from ``(3, 4)``, ``[3, 4]`` or ``"3/4"`` (see :func:`accompy.chord_parsers.check_time_signature`)."""
    from .chord_parsers import (
        check_time_signature,
    )  # lazily, like this module's other imports

    return check_time_signature(time_signature)


def _is_beat_pairs(chords) -> bool:
    """Whether ``chords`` is a list of ``(chord, beats)`` pairs (durations are already beats)."""
    return (
        isinstance(chords, (list, tuple))
        and len(chords) > 0
        and all(
            isinstance(c, (list, tuple))
            and len(c) == 2
            and isinstance(c[0], str)
            and isinstance(c[1], (int, float))
            for c in chords
        )
    )


def _bar_signature(chords, time_signature, rhythmic_skeleton) -> tuple[int, int] | None:
    """The time signature to count ``chords`` in; ``None`` keeps whatever the input says.

    Explicit ``time_signature`` wins (a ``"3/4"`` string or a tuple; anything else is a
    ValueError). Otherwise a chart without a signature of its own (a string that is not an
    iReal URL, a list of chords or bars) takes the skeleton's measure length (its pattern sums to the beats ``apply_skeleton``
    groups bars by), so a waltz skeleton makes 3-beat bars. A Score, an iReal URL, a
    ChordSequence and a list of ``(chord, beats)`` pairs keep what they have.

    >>> _bar_signature("| C |", None, "waltz_whole"), _bar_signature("| C |", "6/8", "waltz_whole")
    ((3, 4), (6, 8))
    >>> _bar_signature("| C |", None, "whole_note"), _bar_signature("| C |", None, None)
    ((4, 4), None)
    >>> _bar_signature([("C", 4)], None, "waltz_whole") is None  # beats are already beats
    True
    """
    from .base import Score
    from .converters import ChordSequence
    from .rhythmic_skeletons import resolve_skeleton

    if time_signature is not None:
        return _check_signature(time_signature)
    own = (
        isinstance(chords, (Score, ChordSequence))
        or _is_beat_pairs(chords)
        or (
            isinstance(chords, str)
            and chords.strip().startswith(("irealbook://", "irealb://"))
        )
    )
    if own or rhythmic_skeleton is None:
        return None
    beats = sum(resolve_skeleton(rhythmic_skeleton))
    return (int(beats), 4) if beats == int(beats) and beats > 0 else None


def _warn_if_measures_differ(signature, rhythmic_skeleton) -> None:
    """Warn when the skeleton's measure is not the chart's bar: it regroups chords by its own."""
    from .rhythmic_skeletons import resolve_skeleton

    measure = sum(resolve_skeleton(rhythmic_skeleton))
    if measure != signature[0]:
        warnings.warn(
            f"time signature {signature[0]}/{signature[1]} but the rhythmic skeleton "
            f"{rhythmic_skeleton!r} has {measure:g}-beat measures: its strikes regroup the "
            "chords by its own measure. Pick a skeleton of the same length.",
            UserWarning,
            stacklevel=3,
        )


def chord_beats(
    chords,
    *,
    bpm: int = 100,
    time_signature: tuple[int, int] | str | None = None,
    rhythmic_skeleton: str | tuple[float, ...] | None = None,
) -> float:
    """The beats of one pass of ``chords``: what :func:`render_chords` loops.

    Takes the same ``chords``, ``time_signature`` and ``rhythmic_skeleton`` as
    :func:`render_chords`, so a caller can estimate the rendered length (beats times
    ``60 / bpm`` times the loops) without rendering. ``bpm`` does not change the beats; it
    is accepted so the same keyword arguments can be passed to both functions.

    >>> chord_beats("| C | G | Am | F |")
    16.0
    >>> chord_beats("| C | G | Am | F |", time_signature=(3, 4))
    12.0
    >>> chord_beats("| C | G | Am | F |", rhythmic_skeleton="waltz_whole")
    12.0
    >>> chord_beats([("C", 2), ("G", 2)])
    4.0
    """
    signature = _bar_signature(chords, time_signature, rhythmic_skeleton)
    return float(
        _ensure_chord_sequence(chords, bpm=bpm, time_signature=signature).total_beats
    )


# ---------------------------------------------------------------------------
# AI enhancement (Suno via arioso)
# ---------------------------------------------------------------------------


def _suno_enhance(
    audio_path: str,
    prompt: str,
    *,
    suno_mode: str = "cover",
    instrumental: bool = True,
    model: str = "",
    audio_weight: float = 0.99,
    style_weight: float = 0.51,
    weirdness: float = 0.0,
    wait_for_completion: bool = True,
    poll_interval: float = 15.0,
    timeout: float = 600.0,
    **kwargs,
) -> bytes:
    """Enhance audio via Suno (arioso.platforms.sunoapi).

    Returns the audio bytes of the first completed song.
    """
    try:
        from arioso.registry import get_platform
    except ImportError:
        raise ImportError(
            "AI enhancement requires the 'arioso' package. "
            "Install it with: pip install arioso\n"
            "Then set the SUNO_API_KEY environment variable."
        )

    adapter = get_platform("sunoapi")["adapter"]

    common_kwargs = dict(
        audio_source=audio_path,
        style=prompt,
        instrumental=instrumental,
        model=model,
        audio_weight=audio_weight,
        style_weight=style_weight,
        wait_for_completion=wait_for_completion,
        poll_interval=poll_interval,
        timeout=timeout,
    )

    if suno_mode == "cover":
        songs = adapter.upload_cover(weirdness=weirdness, **common_kwargs)
    elif suno_mode == "extend":
        songs = adapter.upload_extend(**common_kwargs)
    else:
        raise ValueError(f"suno_mode must be 'cover' or 'extend', got {suno_mode!r}")

    # Take the first completed song
    for song in songs:
        if song.status == "complete":
            fetched = adapter.fetch_audio(song)
            return fetched.audio.audio_bytes

    raise RuntimeError(
        f"Suno generation completed but no audio was returned. "
        f"Songs: {[s.status for s in songs]}"
    )


# ---------------------------------------------------------------------------
# Main public API
# ---------------------------------------------------------------------------


def render_chords(
    chords,
    *,
    # Rhythm and tempo
    rhythmic_skeleton: str | tuple[float, ...] = "whole_note",
    bpm: int = 100,
    time_signature: tuple[int, int] | str | None = None,
    transpose: int = 0,
    # Duration control
    n_loops: int | None = None,
    max_seconds: float | None = None,
    # AI enhancement
    ai_enhance: Union[bool, Callable, None] = False,
    suno_mode: str = "cover",
    prompt_template: str = "{genre} backing track with {instruments}",
    genre: str = "jazz",
    instruments: list[str] | None = None,
    # Suno kwargs (passed through when using default enhancer)
    audio_weight: float = 0.99,
    style_weight: float = 0.51,
    weirdness: float = 0.0,
    model: str = "",
    instrumental: bool = True,
    wait_for_completion: bool = True,
    poll_interval: float = 15.0,
    timeout: float = 600.0,
    # Pipeline step overrides
    chords_to_midi_audio: Callable | None = None,
    audio_to_enhanced_audio: Callable | None = None,
    # Storage (MutableMapping, default=dol.Files-backed)
    midi_store: MutableMapping | None = None,
    midi_audio_store: MutableMapping | None = None,
    enhanced_audio_store: MutableMapping | None = None,
    # Accompy pipeline passthrough
    resolver: str | None = None,
    midi_gen: str | None = None,
    audio_renderer: str | None = None,
    soundfont: str | None = None,
    sr: int = 44100,
) -> str:
    """Render chords to a high-quality audio file, optionally AI-enhanced.

    Args:
        chords: Chord input — string (``"| Dm7 | G7 | C^7 |"``), iReal URL,
            :class:`~accompy.converters.ChordSequence`, :class:`~accompy.base.Score`,
            or list of ``(chord, beats)`` tuples.
        rhythmic_skeleton: Restrike pattern within each measure.
        bpm: Tempo in beats per minute.
        time_signature: Bar length of the chart, ``(3, 4)`` or ``"3/4"``. Default: the
            skeleton's measure length (``waltz_*`` make 3-beat bars) for a chart that has
            no signature of its own; a Score or iReal URL keeps its own, and a
            ChordSequence or a list of ``(chord, beats)`` pairs its durations. See
            :func:`chord_beats`. A signature whose bar differs from the skeleton's measure
            (``(3, 4)`` with ``whole_note``) warns: the skeleton regroups the chords by its
            own measure.
        transpose: Semitones to transpose (positive=up, negative=down).
        n_loops: Explicit number of loops. Mutually exclusive with *max_seconds*.
        max_seconds: Target maximum duration; computes loop count automatically.
            Defaults to 210 (3.5 min) when neither *n_loops* nor *max_seconds*
            is given.
        ai_enhance: ``False``/``None`` (default) to skip; ``True`` for Suno enhancement (a paid
            call, opt-in only); or a callable ``(audio_path, prompt, **kw) → bytes``.
        suno_mode: ``"cover"`` (default, re-generates in style) or ``"extend"``.
        prompt_template: Template with ``{genre}`` and ``{instruments}`` placeholders.
        genre: Genre/style tags for the AI prompt.
        instruments: Instrument list for the AI prompt. Defaults to
            ``["piano", "bass", "drums"]``.
        audio_weight: How much the source audio influences AI output (0–1).
        style_weight: How much the style prompt influences AI output (0–1).
        weirdness: Creative deviation for cover mode (0–1).
        model: Suno model version (e.g. ``"V4_5"``).
        instrumental: If True, generate without vocals.
        wait_for_completion: If True, poll until AI generation is ready.
        poll_interval: Seconds between AI status checks.
        timeout: Max seconds to wait for AI completion.
        chords_to_midi_audio: Override for the MIDI audio rendering step.
            Callable: ``(ChordSequence, **kw) → AudioData``.
        audio_to_enhanced_audio: Override for the AI enhancement step; giving one
            counts as opting in to enhancement.
            Callable: ``(audio_path, prompt, **kw) → bytes``.
        midi_store: Optional store for MIDI files. ``None`` = don't persist MIDI.
        midi_audio_store: Store for rendered MIDI audio. ``None`` = default
            file store under ``~/.local/share/accompy/artifacts/midi_audio/``.
        enhanced_audio_store: Store for AI-enhanced audio. ``None`` = default
            file store under ``~/.local/share/accompy/artifacts/enhanced_audio/``.
        resolver: Chord resolver backend name.
        midi_gen: MIDI generator backend name.
        audio_renderer: Audio renderer backend name.
        soundfont: Path to a SoundFont file.
        sr: Sample rate for MIDI audio rendering.

    Returns:
        Filesystem path to the final audio file.
    """
    from .pipeline import (
        chords_to_audio,
        _transpose_chord_sequence,
        _repeat_chord_sequence,
    )
    from .rhythmic_skeletons import apply_skeleton

    # --- Defaults ---
    if instruments is None:
        instruments = ["piano", "bass", "drums"]

    # --- 1. Coerce input to ChordSequence ---
    signature = _bar_signature(chords, time_signature, rhythmic_skeleton)
    cs = _ensure_chord_sequence(chords, bpm=bpm, time_signature=signature)
    _warn_if_measures_differ(cs.time_signature, rhythmic_skeleton)

    # --- 2. Transpose ---
    if transpose != 0:
        cs = _transpose_chord_sequence(cs, transpose)

    # --- 3. Compute loop count ---
    effective_n_loops = _compute_n_loops(
        cs.total_beats, bpm, n_loops=n_loops, max_seconds=max_seconds
    )

    # --- 4. Build chords representation for keying ---
    # a chord that is not one whole bar carries its exact length, so (C 3, G 3) and (C 2, G 2)
    # differ; after a separator no chord symbol holds (MusicGen symbols hold ":"). A chart of
    # whole bars keeps the key it always had.
    bar = float(cs.time_signature[0]) if cs.time_signature else 4.0
    chords_repr = "|".join(
        sym if dur == bar else f"{sym}\x1f{float(dur)!r}" for sym, dur in cs.chords
    )

    # --- 5. Initialize stores ---
    if midi_audio_store is None:
        midi_audio_store = _default_store("midi_audio")
    if enhanced_audio_store is None:
        enhanced_audio_store = _default_store("enhanced_audio")

    # --- 6. MIDI audio rendering (with caching) ---
    render_settings = dict(
        resolver=resolver,
        midi_gen=midi_gen,
        audio_renderer=audio_renderer,
        soundfont=str(soundfont) if soundfont is not None else None,
        sr=None
        if sr == 44100
        else sr,  # 44100 is the default: its keys stay as they were
        chords_to_midi_audio=_callable_id(chords_to_midi_audio),
        notes=_notes_played(cs, resolver),
    )
    midi_audio_key = _make_artifact_key(
        chords_repr,
        bpm=bpm,
        transpose=transpose,
        skeleton=rhythmic_skeleton,
        n_loops=effective_n_loops,
        time_signature=cs.time_signature,
        settings=render_settings,
    )

    if midi_audio_key not in midi_audio_store:
        # Apply skeleton to one pass, then repeat
        expanded = apply_skeleton(cs, rhythmic_skeleton)
        if effective_n_loops > 1:
            repeated = _repeat_chord_sequence(expanded, effective_n_loops)
        else:
            repeated = expanded

        # Render to audio
        if chords_to_midi_audio is not None:
            audio_data = chords_to_midi_audio(repeated, bpm=bpm)
        else:
            audio_data = chords_to_audio(
                repeated,
                resolver=resolver,
                midi_gen=midi_gen,
                audio_renderer=audio_renderer,
                soundfont=soundfont,
                tempo=bpm,
                sr=sr,
            )

        midi_audio_store[midi_audio_key] = audio_data.to_wav_bytes()

        # Optionally persist MIDI
        if midi_store is not None:
            from .pipeline import chords_to_midi as _chords_to_midi

            midi_key = midi_audio_key.replace(".wav", ".mid")
            midi_data = _chords_to_midi(
                repeated,
                resolver=resolver,
                midi_gen=midi_gen,
                tempo=bpm,
            )
            midi_store[midi_key] = midi_data.to_bytes()

    # --- 7. AI enhancement (with caching) ---
    if not ai_enhance and audio_to_enhanced_audio is None:
        return _get_audio_path(midi_audio_store, midi_audio_key)

    prompt = _build_prompt(prompt_template, genre, instruments)

    # Determine enhancement function
    if audio_to_enhanced_audio is not None:
        enhance_fn = audio_to_enhanced_audio
    elif callable(ai_enhance):
        enhance_fn = ai_enhance
    else:
        enhance_fn = _suno_enhance

    enhancement = _non_default_enhancement(
        prompt_template=prompt_template,
        suno_mode=suno_mode,
        model=model,
        audio_weight=audio_weight,
        style_weight=style_weight,
        weirdness=weirdness,
        instrumental=instrumental,
        enhancer=None if enhance_fn is _suno_enhance else _callable_id(enhance_fn),
    )

    enhanced_key = _make_artifact_key(
        chords_repr,
        bpm=bpm,
        transpose=transpose,
        skeleton=rhythmic_skeleton,
        n_loops=effective_n_loops,
        genre=genre,
        instruments=instruments,
        suffix=".mp3",
        time_signature=cs.time_signature,
        settings={**render_settings, **enhancement},
    )

    if enhanced_key not in enhanced_audio_store:
        midi_audio_path = _get_audio_path(midi_audio_store, midi_audio_key)

        audio_bytes = enhance_fn(
            midi_audio_path,
            prompt,
            suno_mode=suno_mode,
            instrumental=instrumental,
            model=model,
            audio_weight=audio_weight,
            style_weight=style_weight,
            weirdness=weirdness,
            wait_for_completion=wait_for_completion,
            poll_interval=poll_interval,
            timeout=timeout,
        )

        enhanced_audio_store[enhanced_key] = audio_bytes

    return _get_audio_path(enhanced_audio_store, enhanced_key)


# ---------------------------------------------------------------------------
# Batch rendering
# ---------------------------------------------------------------------------


def render_chords_batch(
    configs: Iterable[dict],
    **shared_kwargs,
) -> list[str]:
    """Run :func:`render_chords` for each config dict.

    Each dict in *configs* is merged with *shared_kwargs* (per-config values
    take priority over shared defaults).

    Args:
        configs: Iterable of dicts, each containing keyword arguments for
            :func:`render_chords`.
        **shared_kwargs: Default arguments applied to every config.

    Returns:
        List of filesystem paths to the final audio files.

    Example::

        >>> from itertools import product
        >>> configs = [
        ...     dict(chords="| Dm7 | G7 | C^7 |", genre=g, bpm=b)
        ...     for g, b in product(["jazz", "lofi"], [100, 120])
        ... ]
        >>> paths = render_chords_batch(configs, ai_enhance=False)  # doctest: +SKIP
    """
    results = []
    for i, config in enumerate(configs):
        merged = {**shared_kwargs, **config}
        chords = merged.pop("chords", None)
        if chords is None:
            raise ValueError(
                f"Config at index {i} is missing the required 'chords' key."
            )
        try:
            path = render_chords(chords, **merged)
            results.append(path)
        except Exception as e:
            print(f"  FAILED config {i}: {e}")
            results.append("")
    return results
