"""
Main accompaniment generation module.

Integrates all components (patterns, chord resolution, MIDI rendering,
synthesis) to provide the main accompy API.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any, Optional, Union, Literal

from .base import Score, AccompanimentConfig, ensure_score, BackendType, StyleName
from .patterns import get_pattern_registry
from .chord_resolution import get_chord_resolver
from .chord_spelling import is_no_chord
from .renderers.midi import (
    END_MARK,
    bar_chord_spans,
    events_to_midi_file,
    generate_builtin_midi,
    silent_end,
    style_time_signature,
)
from .synthesis import get_default_backend


# Default values — loaded lazily from ~/.config/accompy/defaults.json
# (seeded from _seed_data/config/defaults.json on first access).
# These module-level constants are the hardcoded fallbacks used when the
# config file hasn't been accessed yet (e.g., function signatures).


def _load_defaults() -> dict:
    """Load user defaults from the config file."""
    from .data_access import load_resource_json, get_config
    import json

    path = get_config("defaults.json")
    return json.loads(path.read_text())


DFLT_STYLE: StyleName = "swing"
DFLT_TEMPO = 120
DFLT_REPEATS = 1
DFLT_USE_MMA = True
DFLT_AUTOPLAY = False


def generate_accompaniment(
    chords: Any,
    *,
    style: StyleName = DFLT_STYLE,
    tempo: int = DFLT_TEMPO,
    repeats: int = DFLT_REPEATS,
    output_path: Optional[Union[str, Path]] = None,
    output_format: Optional[Literal["wav", "mp3", "flac", "midi", "mid"]] = None,
    config: Optional[AccompanimentConfig] = None,
    use_mma: bool = DFLT_USE_MMA,
    backend: Optional[BackendType] = None,
    autoplay: bool = DFLT_AUTOPLAY,
) -> Path:
    """
    Generate an accompaniment audio file from a chord progression.

    This is the main entry point for accompy. It generates backing tracks
    with bass, drums, and piano from chord progressions.

    Args:
        chords: Chord progression (string, Score, list of tuples, iReal URL)
        style: Musical style (swing, bossa, rock, ballad, funk, latin, waltz, blues)
        tempo: Tempo in BPM
        repeats: Number of times to repeat the progression
        output_path: Where to save the file (None = temp file)
        output_format: Output format (wav, mp3, flac, midi)
        config: Full configuration object (overrides other params if provided)
        use_mma: If True and MMA available, use MMA backend
        backend: Explicitly select backend ('auto', 'mma', 'builtin'). 'auto', the
            default, is MMA when it is installed and can play what is asked. The built-in
            engine plays the rest, and what MMA fails on: patterns or a chord resolver of your own, a style with
            no MMA groove, a meter the groove cannot be cut to. 'mma' always plays MMA's
            own grooves and chords (Swing for a style with no groove).
        autoplay: If True, automatically play the generated audio

    Returns:
        Path to the generated audio/MIDI file

    Example:
        >>> from accompy import generate_accompaniment
        >>> path = generate_accompaniment("| C | Am | F | G |", style="bossa", tempo=140)  # doctest: +SKIP
        >>> print(f"Generated: {path}")  # doctest: +SKIP

    Note:
        Requires FluidSynth and a SoundFont for audio rendering.
        For MIDI-only output, use output_format="midi".
    """
    # Build config
    if config is None:
        config = AccompanimentConfig(style=style, tempo=tempo, repeats=repeats)
    else:
        # If config provided, override with explicit params if given
        if style != DFLT_STYLE:
            config.style = style
        if tempo != DFLT_TEMPO:
            config.tempo = tempo
        if repeats != DFLT_REPEATS:
            config.repeats = repeats

    # Determine output format from path or argument
    if output_path is not None:
        out_path = Path(output_path)
        suffix = out_path.suffix.lstrip(".").lower()
        if output_format is None:
            if suffix in ("wav", "mp3", "flac"):
                output_format = suffix  # type: ignore[assignment]
            elif suffix in ("mid", "midi"):
                output_format = "midi"

    if output_format is not None:
        if output_format == "mid":
            output_format = "midi"
        config.output_format = output_format  # type: ignore[assignment]

    # Ensure Score object
    score = ensure_score(
        chords,
        time_signature=style_time_signature(
            config.pattern_source or get_pattern_registry(), config.style
        ),
    )

    # Determine output path
    if output_path is None:
        suffix = (
            ".mid" if config.output_format == "midi" else f".{config.output_format}"
        )
        fd, tmp_path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        output_path = Path(tmp_path)
    else:
        output_path = Path(output_path)

    # Normalize file extension
    known_suffixes = {".wav", ".mp3", ".flac", ".mid", ".midi"}
    if output_path.suffix.lower() not in known_suffixes:
        if config.output_format == "midi":
            output_path = output_path.with_suffix(".mid")
        else:
            output_path = output_path.with_suffix(f".{config.output_format}")

    # If MIDI requested, ensure MIDI extension
    if config.output_format == "midi" and output_path.suffix.lower() not in (
        ".mid",
        ".midi",
    ):
        output_path = output_path.with_suffix(".mid")

    # Select backend
    if backend is None:
        backend = "auto" if use_mma else "builtin"
    selected_backend: BackendType = backend
    if backend == "auto":
        suits_mma = _suits_mma(score, config) and _mma_available()
        selected_backend = "mma" if suits_mma else "builtin"
    elif backend == "mma" and not _mma_available():
        raise RuntimeError(
            "MMA backend requested but MMA is not available. "
            "Install MMA (see https://www.mellowood.ca/mma/) or use backend='builtin'."
        )

    # Generate MIDI
    midi_path = None
    if selected_backend == "mma":
        try:
            midi_path = _generate_via_mma(score, config)
        except RuntimeError as error:  # a chord or groove MMA does not know
            if backend != "auto":
                raise
            warnings.warn(f"{error}\nUsing the built-in engine instead.", stacklevel=2)
    if midi_path is None:
        # Use new modular renderer
        pattern_source = config.pattern_source or get_pattern_registry()
        chord_resolver = config.chord_resolver or get_chord_resolver()

        midi_path = generate_builtin_midi(
            score,
            config,
            pattern_source=pattern_source,
            chord_resolver=chord_resolver,
        )

    # MIDI-only output
    if config.output_format == "midi":
        if midi_path != output_path:
            import shutil

            shutil.move(str(midi_path), str(output_path))

        if autoplay:
            raise ValueError(
                "autoplay=True is only supported for audio outputs, not MIDI"
            )
        return output_path

    # Render MIDI to audio
    synth_backend = config.synthesis_backend or get_default_backend()
    synth_backend.render_to_file(midi_path, output_path, sample_rate=config.sample_rate)

    # Clean up temp MIDI file
    if midi_path.exists() and midi_path != output_path:
        midi_path.unlink()

    # Auto-play if requested
    if autoplay:
        play_audio(output_path)

    return output_path


def play_audio(audio_path: Union[str, Path]) -> bool:
    """
    Play an audio file using the system's default audio player.

    Args:
        audio_path: Path to the audio file

    Returns:
        True if playback started successfully, False otherwise

    Example:
        >>> from accompy import play_audio
        >>> play_audio("/path/to/audio.wav")  # doctest: +SKIP
    """
    import platform

    audio_path = Path(audio_path)
    if not audio_path.exists():
        import warnings

        warnings.warn(f"Audio file not found: {audio_path}", UserWarning)
        return False

    system = platform.system().lower()

    try:
        if system == "darwin":  # macOS
            subprocess.Popen(
                ["afplay", str(audio_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        elif system == "linux":
            # Try common Linux audio players
            for player in ["paplay", "aplay", "ffplay", "mpg123", "play"]:
                try:
                    subprocess.Popen(
                        [player, str(audio_path)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True
                except FileNotFoundError:
                    continue
            import warnings

            warnings.warn(
                "No audio player found. Install: paplay, aplay, ffplay, mpg123, or sox",
                UserWarning,
            )
            return False
        elif system == "windows":
            subprocess.Popen(
                ["start", str(audio_path)],
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        else:
            import warnings

            warnings.warn(f"Auto-play not supported on {system}", UserWarning)
            return False
    except Exception as e:
        import warnings

        warnings.warn(f"Failed to play audio: {e}", UserWarning)
        return False


def check_dependencies() -> dict[str, bool]:
    """
    Check which dependencies are available.

    Returns:
        Dict mapping dependency name to availability status

    Example:
        >>> deps = check_dependencies()
        >>> 'midiutil' in deps
        True
    """
    from .synthesis.fluidsynth import FluidSynthBackend, find_default_soundfont

    return {
        "mma": _mma_available(),
        "fluidsynth": FluidSynthBackend.is_available(),
        "soundfont": find_default_soundfont() is not None,
        "midiutil": _check_import("midiutil"),
        "midi2audio": _check_import("midi2audio"),
    }


def print_setup_instructions():
    """Print installation instructions for missing dependencies."""
    deps = check_dependencies()

    if all(deps.values()):
        print("✓ All dependencies installed!")
        return

    print("=== Missing Dependencies ===\n")

    if not deps["fluidsynth"]:
        print("FluidSynth (required for audio rendering):")
        print("  macOS:  brew install fluidsynth")
        print("  Ubuntu: sudo apt-get install fluidsynth")
        print(
            "  Windows: Download from https://github.com/FluidSynth/fluidsynth/releases\n"
        )

    if not deps["soundfont"]:
        print("SoundFont (required for instrument sounds):")
        print("  Download FluidR3_GM.sf2 from:")
        print("  https://member.keymusician.com/Member/FluidR3_GM/index.html")
        print("  Place in: ~/.fluidsynth/default_sound_font.sf2\n")

    if not deps["mma"]:
        print("MMA - Musical MIDI Accompaniment (recommended for realistic tracks):")
        print("  pip install mma  # or")
        print("  git clone https://github.com/infojunkie/mma")
        print("  (See https://www.mellowood.ca/mma/ for details)\n")

    if not deps["midiutil"]:
        print("midiutil (for MIDI generation):")
        print("  pip install midiutil\n")

    if not deps["midi2audio"]:
        print("midi2audio (optional Python wrapper for FluidSynth):")
        print("  pip install midi2audio\n")


# =============================================================================
# MMA Backend (extracted from original accompy.py)
# =============================================================================


_mma_grooves_initialized = False


def _ensure_mma_grooves():
    """Initialize MMA groove database if not already done."""
    global _mma_grooves_initialized
    if _mma_grooves_initialized:
        return
    try:
        subprocess.run([_find_mma(), "-g"], capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    _mma_grooves_initialized = True


def _generate_via_mma(score: Score, config: AccompanimentConfig) -> Path:
    """Generate MIDI using MMA (Musical MIDI Accompaniment)."""
    mma_path = Path(tempfile.mktemp(suffix=".mma"))
    midi_path = mma_path.with_suffix(".mid")

    if score.measures and all(is_no_chord(c) for bar in score.measures for c in bar):
        end = silent_end(score, repeats=max(1, config.repeats))
        return events_to_midi_file(  # MMA writes no file when there is nothing to play
            [], midi_path, config.tempo, score.time_signature, end_beat=end
        )

    _ensure_mma_grooves()

    # Create MMA file content
    mma_content = _score_to_mma(score, config)

    done = False
    try:
        mma_path.write_text(mma_content)
        _run_mma(mma_path, midi_path)
        done = True
    finally:
        mma_path.unlink(missing_ok=True)
        if not done:
            midi_path.unlink(missing_ok=True)

    return midi_path


def _run_mma(mma_path: Path, midi_path: Path) -> None:
    """Have MMA write ``midi_path``; a RuntimeError says why it did not."""
    try:
        subprocess.run(
            [_find_mma(), str(mma_path), "-f", str(midi_path)],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        error_msg = (e.stderr or e.stdout or "").strip()
        raise RuntimeError(f"MMA failed: {error_msg}")
    except FileNotFoundError:
        raise RuntimeError("MMA not found. Install from https://www.mellowood.ca/mma/")


#: The MMA track types that play each part. A groove may give a part several tracks, of
#: several types (a walking bass, a guitar and a piano comping).
_MMA_TRACK_TYPES = {
    "drums": ("Drum",),
    "bass": ("Bass", "Walk"),
    "comping": ("Chord", "Arpeggio", "Scale", "Plectrum", "Aria", "Melody"),
}
#: The part an instrument plays: MMA's grooves do not tell a piano from a guitar.
_PART_OF_INSTRUMENT = {
    "drums": "drums",
    "bass": "bass",
    "piano": "comping",
    "guitar": "comping",
}


def _instruments_on(config: AccompanimentConfig) -> list[str]:
    """The instruments that play; one ``config.instruments`` does not name has its default."""
    enabled = {**AccompanimentConfig().instruments, **config.instruments}
    return [inst for inst in _PART_OF_INSTRUMENT if enabled[inst]]


def _stock_patterns():
    """The patterns accompy ships, whatever has been registered since."""
    from .patterns import PatternRegistry

    stock = PatternRegistry()
    stock.register_builtin_patterns()
    return stock


def _is_customized(config: AccompanimentConfig) -> bool:
    """Whether the caller has patterns or a chord resolver that only the built-in engine plays."""
    from .chord_resolution import tonal_resolver

    if config.pattern_source or config.chord_resolver:
        return True
    if get_chord_resolver() is not tonal_resolver:
        return True
    stock, style = _stock_patterns(), config.style
    return style in stock and get_pattern_registry().get(style) != stock[style]


def _groove_bar(style: StyleName) -> int | None:
    """The beats in a bar of the style's groove; None for a groove the user chose."""
    from .data_access import packaged_resource_json

    if _get_groove_map().get(style) != packaged_resource_json("groove_map.json").get(
        style
    ):
        return None
    return style_time_signature(_stock_patterns(), style)[0]


def _groove_fits(score: Score, style: StyleName) -> bool:
    """Whether the style's groove, cut if need be, has the score's bars and their chords."""
    groove_bar = _groove_bar(style)
    if groove_bar is None:  # its meter is not known here: the user's choice stands
        return True
    beats, unit = score.time_signature
    most_chords = max(map(len, score.measures), default=0)
    return unit == 4 and most_chords <= beats <= groove_bar


def _suits_mma(score: Score, config: AccompanimentConfig) -> bool:
    """Whether MMA can play ``score`` as ``config`` asks."""
    return (
        not _is_customized(config)
        and config.style in _get_groove_map()
        and bool(_instruments_on(config))
        and _groove_fits(score, config.style)
    )


def _meter_lines(score: Score, config: AccompanimentConfig) -> list[str]:
    """The lines that give a groove the score's meter; none when it keeps its own."""
    style = _style_with_groove(config.style)
    groove_bar = _groove_bar(style)
    if groove_bar is None or not _groove_fits(score, style):
        return []
    beats, unit = score.time_signature
    lines = [f"TimeSig {beats}/{unit}"]
    n_bars = len(score.measures) * max(1, config.repeats)
    if n_bars and beats < groove_bar:
        lines.append(f"Truncate {beats} Count={n_bars}")
    return lines


def _score_to_mma(score: Score, config: AccompanimentConfig) -> str:
    """Convert Score to MMA format."""
    lines = [
        f"// Generated by accompy",
        f"// {score.title}",
        "",
        f"Tempo {config.tempo}",
        "",
        f"Groove {_style_to_groove(config.style)}",
        *_meter_lines(score, config),  # after the groove, which sets its own
        "",
    ]

    instruments = _instruments_on(config)
    parts_on = {_PART_OF_INSTRUMENT[inst] for inst in instruments}
    for part, track_types in _MMA_TRACK_TYPES.items():
        if part not in parts_on:
            lines.append(f"AllTracks {' '.join(track_types)} Off")
    volumes: dict[str, float] = {}  # of a part: its loudest instrument's
    for inst, vol in config.volumes.items():
        if inst in instruments:
            part = _PART_OF_INSTRUMENT[inst]
            volumes[part] = max(volumes.get(part, 0), vol)
    for part, vol in volumes.items():
        # A groove names its tracks (Drum-Kick), each with a volume of its own.
        tracks = " ".join(_MMA_TRACK_TYPES[part])
        lines.append(f"AllTracks {tracks} Volume {round(vol * 100)}%")

    lines.append("")

    groove_bar = _groove_bar(_style_with_groove(config.style))
    bars = _mma_bars(score, repeats=config.repeats, groove_bar=groove_bar)
    return "\n".join([*lines, *bars])


def _mma_bars(
    score: Score, *, repeats: int = 1, groove_bar: int | None = None
) -> list[str]:
    """The numbered bars of a score for MMA, each chord on the beat where it starts: MMA
    gives chords without one a beat each. The beats are those of the built-in engine, in
    a bar no longer than the groove's (``groove_bar`` beats, when known): MMA refuses a
    beat that its bar does not have.

    MMA's Repeat/RepeatEnd only doubles (no count argument), so all repetitions are
    written out.

    Where no chord sounds, no instrument does (``z!``; MMA plays the drums on a ``z``),
    as in the built-in engine. A silent end is marked, or MMA's file would stop before it.

    >>> _mma_bars(Score.from_string("| C A- | F | D-7 G7 C |"))
    ['1 C@1 Am@3', '2 F', '3 Dm7@1 G7@3 C@4']
    """
    beats = score.time_signature[0]
    beats_per_bar = min(beats, groove_bar or beats)

    def bar(measure) -> str:
        chords = [_ireal_chord_to_mma(chord) for chord in measure]
        if len(chords) < 2:
            return "".join(chords) or "z!"
        spans = bar_chord_spans(beats_per_bar, len(chords))
        return " ".join(
            f"{chord}@{start + 1:g}" for chord, (start, _) in zip(chords, spans)
        )

    bars = [bar(measure) for measure in score.measures] * max(1, repeats)
    end = [] if silent_end(score) is None else [f"MidiText {END_MARK}"]
    return [*(f"{number} {chords}" for number, chords in enumerate(bars, 1)), *end]


def _ireal_chord_to_mma(chord: str) -> str:
    """Convert iReal Pro chord notation to MMA chord notation.

    Examples: A- -> Am, C^7 -> Cmaj7, Dh7 -> Dm7b5, Go -> Gdim, N.C. -> z!
    """
    if is_no_chord(chord):
        return "z!"

    # Extract root (letter + optional sharp/flat)
    i = 1
    if i < len(chord) and chord[i] in "b#":
        i += 1
    root = chord[:i]
    quality = chord[i:]

    # Map iReal quality suffixes to MMA equivalents
    replacements = [
        ("^7", "maj7"),
        ("^", "maj"),
        ("-7b5", "m7b5"),
        ("-7", "m7"),
        ("-9", "m9"),
        ("-", "m"),
        ("h7", "m7b5"),
        ("h", "m7b5"),
        ("o7", "dim7"),
        ("o", "dim"),
    ]

    for ireal_suffix, mma_suffix in replacements:
        if quality == ireal_suffix:
            return root + mma_suffix
        # Handle cases like "-7b5" where suffix is a prefix of quality
        if quality.startswith(ireal_suffix) and ireal_suffix != quality:
            remaining = quality[len(ireal_suffix) :]
            return root + mma_suffix + remaining

    return chord


def _style_with_groove(style: StyleName) -> StyleName:
    """``style``, or the default one when it has no MMA groove."""
    return style if style in _get_groove_map() else DFLT_STYLE


def _style_to_groove(style: StyleName) -> str:
    """Map style name to MMA groove name."""
    return _get_groove_map().get(_style_with_groove(style), "Swing")


#: Names the packaged map had and MMA does not, still in the copies users have of it.
_RENAMED_GROOVES = {"Rock": "8Beat", "Funk": "Funk1", "Latin": "Salsa"}


def _get_groove_map() -> dict[str, str]:
    """Load the style-to-MMA-groove mapping from user resources."""
    from .data_access import load_resource_json

    grooves = load_resource_json("groove_map.json")
    return {style: _RENAMED_GROOVES.get(name, name) for style, name in grooves.items()}


# =============================================================================
# Helper Functions
# =============================================================================


def _find_mma() -> str:
    """Find the MMA executable, checking the current Python env's bin dir first."""
    import shutil

    # Check if mma is on PATH
    mma_path = shutil.which("mma")
    if mma_path:
        return mma_path
    # Check in the same bin directory as the current Python interpreter
    env_bin = Path(sys.executable).parent / "mma"
    if env_bin.exists():
        return str(env_bin)
    return "mma"  # fallback to bare command


def _mma_available() -> bool:
    """Check if MMA is available."""
    try:
        result = subprocess.run([_find_mma(), "-v"], capture_output=True, timeout=5)
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _check_import(module_name: str) -> bool:
    """Check if a Python module can be imported."""
    try:
        __import__(module_name)
        return True
    except ImportError:
        return False
