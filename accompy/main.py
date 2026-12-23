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
from pathlib import Path
from typing import Any, Optional, Union, Literal

from .base import Score, AccompanimentConfig, ensure_score, BackendType, StyleName
from .patterns import get_pattern_registry
from .chord_resolution import get_chord_resolver
from .renderers.midi import generate_builtin_midi, style_time_signature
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
            engine plays the rest: patterns or a chord resolver of your own, a style with
            no MMA groove, a bar longer than the groove's. 'mma' always plays MMA's own
            grooves and chords, and raises ValueError for a style or bar it has none for.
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
        fits_mma = not (_is_customized(config) or _mma_obstacle(score, config))
        selected_backend = "mma" if fits_mma and _mma_available() else "builtin"
    elif backend == "mma" and not _mma_available():
        raise RuntimeError(
            "MMA backend requested but MMA is not available. "
            "Install MMA (see https://www.mellowood.ca/mma/) or use backend='builtin'."
        )

    # Generate MIDI
    if selected_backend == "mma":
        midi_path = _generate_via_mma(score, config)
    else:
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
    _ensure_mma_grooves()

    # Create MMA file content
    mma_content = _score_to_mma(score, config)

    # Write to temp file
    mma_path = Path(tempfile.mktemp(suffix=".mma"))
    with open(mma_path, "w") as f:
        f.write(mma_content)

    # Run MMA
    midi_path = mma_path.with_suffix(".mid")

    try:
        result = subprocess.run(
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

    return midi_path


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


def _is_customized(config: AccompanimentConfig) -> bool:
    """Whether the caller has patterns or a chord resolver that only the built-in engine plays."""
    from .chord_resolution import tonal_resolver
    from .patterns import PatternRegistry

    if config.pattern_source or config.chord_resolver:
        return True
    if get_chord_resolver() is not tonal_resolver:
        return True
    stock = PatternRegistry()
    stock.register_builtin_patterns()
    style = config.style
    return style in stock and get_pattern_registry().get(style) != stock[style]


def _bar_in_quarters(time_signature: tuple[int, int]) -> float:
    beats, unit = time_signature
    return beats * 4 / unit


def _groove_bar(style: StyleName) -> float:
    """The length, in quarter notes, of a bar of the style's groove."""
    registry = get_pattern_registry()
    if style not in registry:
        return 4
    return _bar_in_quarters(style_time_signature(registry, style))


def _mma_obstacle(score: Score, config: AccompanimentConfig) -> str:
    """Why MMA cannot play ``score`` as ``config`` asks; ``""`` when it can."""
    if not _instruments_on(config):
        return "no instrument is on"
    if config.style not in _get_groove_map():
        return f"no MMA groove is set for the style {config.style!r}"
    if _bar_in_quarters(score.time_signature) > _groove_bar(config.style):
        beats, unit = score.time_signature
        return f"a bar of {beats}/{unit} is longer than the {config.style!r} groove's"
    return ""


def _score_to_mma(score: Score, config: AccompanimentConfig) -> str:
    """Convert Score to MMA format; ``ValueError`` for what MMA cannot play."""
    if obstacle := _mma_obstacle(score, config):
        raise ValueError(f"MMA cannot play this: {obstacle}. Use backend='builtin'.")
    beats, unit = score.time_signature
    lines = [
        f"// Generated by accompy",
        f"// {score.title}",
        "",
        f"Tempo {config.tempo}",
        "",
        f"Groove {_get_groove_map()[config.style]}",
        f"TimeSig {beats}/{unit}",  # after the groove, which sets its own
    ]
    n_bars = len(score.measures) * max(1, config.repeats)
    bar = _bar_in_quarters(score.time_signature)
    if n_bars and bar < _groove_bar(config.style):
        lines.append(f"Truncate {bar:g} Count={n_bars}")
    lines.append("")

    instruments = _instruments_on(config)
    parts_on = {_PART_OF_INSTRUMENT[inst] for inst in instruments}
    for part, track_types in _MMA_TRACK_TYPES.items():
        if part not in parts_on:
            lines.append(f"AllTracks {' '.join(track_types)} Off")
    for inst, vol in config.volumes.items():
        if inst in instruments:
            track = _MMA_TRACK_TYPES[_PART_OF_INSTRUMENT[inst]][0]
            lines.append(f"{track} Volume {int(vol * 100)}")

    lines.append("")

    # Add measures — convert iReal chord notation to MMA notation
    # MMA's Repeat/RepeatEnd only doubles (no count argument),
    # so we explicitly write out all repetitions.
    bar_num = 1
    for _ in range(max(1, config.repeats)):
        for measure in score.measures:
            chords = (
                " ".join(_ireal_chord_to_mma(c) for c in measure) if measure else "z"
            )
            lines.append(f"{bar_num} {chords}")
            bar_num += 1

    return "\n".join(lines)


def _ireal_chord_to_mma(chord: str) -> str:
    """Convert iReal Pro chord notation to MMA chord notation.

    Examples: A- -> Am, C^7 -> Cmaj7, Dh7 -> Dm7b5, Go -> Gdim
    """
    if not chord or chord == "z":
        return chord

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


def _get_groove_map() -> dict[str, str]:
    """Load the style-to-MMA-groove mapping from user resources."""
    from .data_access import load_resource_json

    return load_resource_json("groove_map.json")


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
