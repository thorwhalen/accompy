"""Chord symbols reach each chord library in its own spelling; no-chords stay silent."""

import pytest

from accompy.chord_resolvers import (
    CHORD_RESOLVERS,
    _try_resolver,
    reads_as_written,
    resolve_chord,
)
from accompy.chord_spelling import chord_spellings, is_no_chord
from accompy.converters import ChordSequence, MidiData, NoteSequence, converter

LIBRARIES = sorted(CHORD_RESOLVERS)

#: A chart's spelling -> the pitch classes above C that it names.
SEVENTH_CHORDS = {
    "C^7": {0, 4, 7, 11},
    "CM7": {0, 4, 7, 11},
    "C\u03947": {0, 4, 7, 11},
    "C-7": {0, 3, 7, 10},
    "Cmin7": {0, 3, 7, 10},
    "C-^7": {0, 3, 7, 11},
    "Ch7": {0, 3, 6, 10},
    "C\u00f87": {0, 3, 6, 10},
    "Co7": {0, 3, 6, 9},
    "C7sus": {0, 5, 7, 10},
    "C+7": {0, 4, 8, 10},
    "C+M7": {0, 4, 8, 11},
    "C7M": {0, 4, 7, 11},
    "Cm7M": {0, 3, 7, 11},
    "C7(9)": {0, 2, 4, 7, 10},
    "C7(5+)": {0, 4, 8, 10},
    "C7(9-)": {0, 1, 4, 7, 10},
    "Cm7(5-)": {0, 3, 6, 10},
    "C(#5)": {0, 4, 8},
    "C7(9b)": {0, 1, 4, 7, 10},
    "C7/9": {0, 2, 4, 7, 10},
    "Cm7(5b)": {0, 3, 6, 10},
    "C-7sus": {0, 5, 7, 10},
    "C\u2077": {0, 4, 7, 10},
    "C:hdim7": {0, 3, 6, 10},
}


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize("symbol, pitches", SEVENTH_CHORDS.items())
def test_every_library_plays_the_chord_a_chart_spells(library, symbol, pitches):
    assert {n % 12 for n in resolve_chord(symbol, library)} == pitches


@pytest.mark.parametrize("library", LIBRARIES)
def test_a_flat_root_is_that_root(library):
    for symbol in ("Bb7", "Bb-7", "B\u266d^7", "Bbo7"):
        assert resolve_chord(symbol, library)[0] % 12 == 10
    assert {n % 12 for n in resolve_chord("B-7", library)} == {11, 2, 6, 9}


@pytest.mark.parametrize("library", LIBRARIES)
def test_commas_part_alterations(library):
    for symbol in ("C7(b9,#5)", "Bb13(b9,#11)", "C7(9,13)", "Dm7(9,11)/G"):
        notes = resolve_chord(symbol, library)
        assert len(notes) > 3 and notes == resolve_chord(
            symbol.replace(",", ""), library
        )


@pytest.mark.parametrize("library", LIBRARIES)
def test_a_sixth_with_altered_degrees_keeps_its_triad(library):
    for symbol in ("C6(9,#11)", "C69#11"):
        assert {0, 4, 7, 9} <= {n % 12 for n in resolve_chord(symbol, library)}


@pytest.mark.parametrize("library", LIBRARIES)
def test_a_symbol_nothing_reads_still_plays(library):
    for symbol in ("?", "Cxyz", "Hm", "%"):
        assert len(resolve_chord(symbol, library)) == 3


@pytest.mark.parametrize("library", LIBRARIES)
def test_an_unknown_extension_plays_a_simpler_chord_not_a_triad(library):
    notes = resolve_chord("C13b9#11sus", library)
    assert {0, 5, 7, 10} <= {n % 12 for n in notes}


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize(
    "symbol", ["C13(b9)", "C13(#9)", "C13b9sus", "C11b9", "C7(b9/13)"]
)
def test_a_simpler_chord_never_has_the_degree_that_was_altered(library, symbol):
    assert 2 not in {n % 12 for n in resolve_chord(symbol, library)}


@pytest.mark.parametrize("library", LIBRARIES)
def test_no_symbol_is_an_error(library):
    for symbol in ("C8", "Dm8", "C7(8)", "G5/8", "C/9", "C((", "C7 8vb"):
        assert all(0 <= n <= 127 for n in resolve_chord(symbol, library))


def test_a_silent_file_is_not_amplified(tmp_path):
    import wave

    import numpy as np

    from accompy.audio_renderers import _read_wav

    def peak_of(samples):
        with wave.open(str(tmp_path / "a.wav"), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(8000)
            f.writeframes(np.array(samples, dtype=np.int16).tobytes())
        return np.abs(_read_wav(str(tmp_path / "a.wav"))).max()

    assert peak_of([0, -1, 1, -1]) == 0
    assert peak_of([0, -300, 600]) == 1


def test_pychord_reads_every_chord_it_knows_as_before():
    from pychord.constants.qualities import DEFAULT_QUALITIES

    pychord = CHORD_RESOLVERS["pychord"]
    for quality, _ in DEFAULT_QUALITIES:
        for root in ("C", "Bb", "F#"):
            symbol = root + quality
            before = _try_resolver(pychord, symbol)
            assert not before or resolve_chord(symbol, "pychord") == before, symbol


def test_a_respelled_symbol_is_stable():
    for symbol in [*SEVENTH_CHORDS, "D6/9/A", "Ab7(b9)", "F#-11", "Eb"]:
        first = chord_spellings(symbol)[0]
        assert chord_spellings(first)[0] == first


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize("symbol", ["N.C.", "NC", "n", "N", "n.c.", ""])
def test_a_no_chord_symbol_is_silent_and_keeps_its_beats(library, symbol):
    assert is_no_chord(symbol)
    chart = ChordSequence([("C", 4.0), (symbol, 3.0), ("G", 4.0)])
    notes = converter.get(ChordSequence, NoteSequence, library)(chart).notes
    assert [bool(chord) for chord, _ in notes] == [True, False, True]
    assert [beats for _, beats in notes] == [4.0, 3.0, 4.0]


@pytest.mark.parametrize("generator", ["pretty_midi", "midiutil", "mido"])
@pytest.mark.parametrize("bars", [[("C", 4.0), ("N.C.", 4.0)], [("N.C.", 8.0)]])
def test_silence_at_the_end_keeps_the_length(generator, bars):
    notes = converter.get(ChordSequence, NoteSequence)(ChordSequence(bars, tempo=120))
    midi = converter.get(NoteSequence, MidiData, generator)(notes)
    midi = MidiData(bytes_=midi.to_bytes(), tempo=120)
    assert midi.to_pretty_midi().get_end_time() == pytest.approx(4.0, abs=0.01)


def test_a_silent_chart_renders_as_silence():
    from accompy.audio_renderers import midi_to_audio_pretty_midi

    chart = ChordSequence([("N.C.", 4.0)], tempo=120)
    midi = converter.get(ChordSequence, MidiData, "pychord+pretty_midi")(chart)
    audio = midi_to_audio_pretty_midi(midi, sr=8000)
    assert len(audio.waveform) == 16000 and not audio.waveform.any()


def _render_key(monkeypatch, chords, **kwargs):
    from accompy.converters import AudioData
    from accompy.rendering import render_chords

    import numpy as np

    silence = AudioData(waveform=np.zeros(8), sr=44100)
    monkeypatch.setattr("accompy.pipeline.chords_to_audio", lambda *a, **k: silence)
    monkeypatch.setattr("accompy.rendering._get_audio_path", lambda store, key: key)
    return render_chords(chords, bpm=100, n_loops=1, midi_audio_store={}, **kwargs)


def test_only_a_chart_that_plays_differently_gets_a_new_cache_key(monkeypatch):
    from accompy.rendering import _make_artifact_key

    def old_key(chords_repr, **settings):
        return _make_artifact_key(
            chords_repr,
            bpm=100,
            transpose=0,
            skeleton="whole_note",
            n_loops=1,
            settings=settings,
        )

    def key(symbol, **kwargs):
        return _render_key(
            monkeypatch, [(symbol, 4.0)], rhythmic_skeleton="whole_note", **kwargs
        )

    assert key("C") == old_key("C")
    assert key("Cmaj7") == old_key("Cmaj7")
    assert key("?") == old_key("?")
    assert key("C^7") != old_key("C^7")
    assert key("N.C.") != old_key("N.C.")
    # what a library reads as written is its own affair
    assert key("C^7", resolver="tonal") == old_key("C^7", resolver="tonal")
    assert not reads_as_written("Bb7", "music21") and reads_as_written("Bb7", "tonal")
    # A chart that was respelled before too may play differently since.
    now = key("C6/9#11", resolver="music21")
    for earlier in (1, 2):
        monkeypatch.setattr("accompy.rendering._SPELLING_VERSION", earlier)
        assert key("C6/9#11", resolver="music21") != now


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize(
    "written, as_",
    [
        ("CMI7", "Cm7"),
        ("CMIN7", "Cm7"),
        ("CMi7", "Cm7"),
        ("CMI", "Cm"),
        ("CMA7", "Cmaj7"),
        ("CMAJ7", "Cmaj7"),
        ("CMaj7", "Cmaj7"),
        ("CmMaj7", "CmM7"),
        ("CMadd9", "Cadd9"),
        ("CM", "C"),
        ("C8", "C"),
        ("Cm6(9,11)", "Cm6/9"),
        ("C6(9,11)", "C6/9"),
    ],
)
def test_two_spellings_of_one_chord(library, written, as_):
    assert resolve_chord(written, library) == resolve_chord(as_, library)


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize(
    "symbol, kept, not_played",
    [
        ("C9#11", {0, 4, 10}, set()),
        ("C7b9#5", {0, 4, 8, 10}, {7}),
        ("C7#5b9", {0, 4, 8, 10}, {7}),
        ("C7b9b5", {0, 4, 6, 10}, {7}),
        ("Cm6(9,11)", {0, 3, 9}, {10}),
    ],
)
def test_what_a_library_cannot_read_is_left_out_not_misread(
    library, symbol, kept, not_played
):
    played = {n % 12 for n in resolve_chord(symbol, library)}
    assert kept <= played and not played & not_played


def test_tonal_keeps_what_it_can_play_of_an_altered_chord():
    def played(symbol):
        return {n % 12 for n in resolve_chord(symbol, "tonal")}

    assert played("C9#11") == {0, 2, 4, 7, 10}
    assert played("CM9#11") == {0, 2, 4, 7, 11}
    assert played("C7b9#11") == {0, 1, 4, 7, 10}
    assert played("C-7b5") == {0, 3, 6, 10}
    assert played("C^7#5") == {0, 4, 8, 11}
    assert played("C^7b5") == {0, 4, 6, 11}
    assert played("Cmb5") == {0, 3, 6}


def test_a_ninth_with_an_altered_eleventh_keeps_that_first():
    """A library that knows the seventh with it plays that, as before."""
    assert chord_spellings("C^9#11")[1:] == [
        "Cmaj9#11",
        "Cmaj7#11",
        "Cmaj9",
        "Cmaj7",
        "C",
    ]


def test_a_sixth_with_an_eleventh_plays_it():
    assert {n % 12 for n in resolve_chord("C6(11)", "music21")} == {0, 4, 5, 7, 9}


@pytest.mark.parametrize("library", ["tonal", "pychord", "mingus"])
def test_a_suspended_chord_stays_one_without_its_altered_fifth(library):
    assert {n % 12 for n in resolve_chord("Csus4#5", library)} == {0, 5, 7}


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_a_wav_is_read_at_any_sample_width(tmp_path, width):
    import wave

    import numpy as np

    from accompy.audio_renderers import _read_wav

    full = 2 ** (8 * width - 1)
    levels = [0.0, 0.5, -0.5, 0.25, -0.25, 2 / full]
    offset = full if width == 1 else 0  # 8-bit samples are unsigned
    samples = [int(level * full) + offset for level in levels]
    path = tmp_path / "a.wav"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(width)
        f.setframerate(8000)
        f.writeframes(
            b"".join(n.to_bytes(width, "little", signed=width > 1) for n in samples)
        )
    assert np.array_equal(_read_wav(str(path)), np.array(levels) * 2)
