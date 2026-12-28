"""Chord symbols reach each chord library in its own spelling; no-chords stay silent."""

import sys

import pytest

from accompy.base import Score
from accompy.chord_resolvers import (
    CHORD_RESOLVERS,
    _try_resolver,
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
    symbols = ["C7(b9,#5)", "Bb13(b9,#11)", "C7(9,13)", "Dm7(9,11)/G"]
    if library == "pychord":  # it plays no 11th that is not written
        symbols.remove("C7(9,13)")
    for symbol in symbols:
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


def _earlier_keys(symbol, **settings):
    """The keys a one-bar chart of ``symbol`` had before its notes were part of them."""
    from accompy.rendering import _make_artifact_key

    return {
        _make_artifact_key(
            symbol,
            bpm=100,
            transpose=0,
            skeleton="whole_note",
            n_loops=1,
            settings={**settings, "spelling": version},
        )
        for version in (None, 1, 2, 3)
    }


def test_only_a_chart_that_every_version_plays_alike_keeps_its_cache_key(monkeypatch):
    def key(symbol, **kwargs):
        return _render_key(monkeypatch, [(symbol, 4.0)], **kwargs)

    for symbol in ("C", "Cmaj7", "Am", "G7", "Dm7"):
        assert key(symbol) in _earlier_keys(symbol)
    for symbol in ("?", "C^7", "N.C.", "Bb7", "Abm", "Fdim", "C7(9,13)"):
        assert key(symbol) not in _earlier_keys(symbol)
    for library in LIBRARIES:
        for symbol in ("C^7", "Bb7", "C6/9#11"):
            assert key(symbol, resolver=library) not in _earlier_keys(
                symbol, resolver=library
            )


def test_a_settled_symbol_is_what_pychord_reads_and_no_more():
    """It plays the plain chord with no respelling, so any earlier render of it is right."""
    from accompy.rendering import _SETTLED_SYMBOL

    qualities = {
        "": (0, 4, 7),
        "m": (0, 3, 7),
        "7": (0, 4, 7, 10),
        "m7": (0, 3, 7, 10),
        "maj7": (0, 4, 7, 11),
    }
    roots = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
    for root, pitch in roots.items():
        for quality, intervals in qualities.items():
            symbol = root + quality
            assert _SETTLED_SYMBOL.fullmatch(symbol)
            notes = _try_resolver(CHORD_RESOLVERS["pychord"], symbol)
            assert notes == resolve_chord(symbol, "pychord")
            assert notes == [48 + pitch + interval for interval in intervals]
    for symbol in ("Do", "Do7", "Bb7", "C#", "Cb5", "C6", "Cm9", "CM7", "Cmaj7/G", "", "c"):
        assert not _SETTLED_SYMBOL.fullmatch(symbol)


@pytest.mark.parametrize("symbol", ["Do7", "Do", "Faug", "Fadd9"])
def test_a_key_does_not_depend_on_what_tonal_reads_by_itself(monkeypatch, symbol):
    from accompy.chord_resolution import tonal_resolver

    def key():
        return _render_key(monkeypatch, [(symbol, 4.0)], resolver="tonal")

    played = tonal_resolver(symbol, transpose=0)
    keys = set()
    for unaided in (played, [60, 64, 67, 70]):  # from tonal 0.0.29 on, and before
        monkeypatch.setattr("tonal.chords.chord_to_notes", lambda symbol: unaided)
        keys.add(key())
    assert len(keys) == 1 and not keys & _earlier_keys(symbol, resolver="tonal")


def _silence(cs, *, bpm):
    import numpy as np

    from accompy.converters import AudioData

    return AudioData(waveform=np.zeros(8), sr=44100)


@pytest.mark.parametrize("step", [None, _silence])
@pytest.mark.parametrize(
    "library, resolver", [("pychord", None), *((name, name) for name in LIBRARIES)]
)
def test_a_chord_a_library_reads_otherwise_gets_another_key(
    monkeypatch, library, resolver, step
):
    def key():
        return _render_key(
            monkeypatch, "| C | C^7 |", resolver=resolver, chords_to_midi_audio=step
        )

    before = key()
    monkeypatch.setitem(CHORD_RESOLVERS, library, lambda symbol: [48, 53, 56])
    assert key() != before


@pytest.mark.parametrize("library", LIBRARIES)
def test_a_plain_chart_gets_another_key_where_a_library_plays_it_otherwise(
    monkeypatch, library
):
    def key():
        return _render_key(monkeypatch, "| G7 |", resolver=library)

    before = key()  # with a library that was missing, say
    monkeypatch.setitem(CHORD_RESOLVERS, library, lambda symbol: [55, 59, 62])
    assert key() != before


def test_another_default_resolver_gets_another_key(monkeypatch):
    before = _render_key(monkeypatch, "| Am |")
    default = converter.default_name(ChordSequence, NoteSequence)
    converter.set_default(ChordSequence, NoteSequence, "mingus")
    try:
        assert _render_key(monkeypatch, "| Am |") != before
    finally:
        converter.set_default(ChordSequence, NoteSequence, default)


def test_the_beats_and_notes_of_a_resolver_of_the_callers_are_in_the_key(monkeypatch):
    keys = set()
    for notes in (
        [([60], 2.0), ([64], 2.0)],
        [([60], 1.0), ([64], 3.0)],
        [([(60, 90)], 4.0)],
        [(["C4"], 4.0)],
    ):
        monkeypatch.setattr(
            converter, "get", lambda *_, notes=notes: lambda cs: NoteSequence(notes)
        )
        keys.add(_render_key(monkeypatch, [("C", 4.0)], resolver="mine"))
    assert len(keys) == 4


def test_a_library_that_is_not_installed_is_an_error_not_a_triad(monkeypatch):
    monkeypatch.setitem(sys.modules, "mingus.core", None)
    with pytest.raises(ImportError):
        resolve_chord("Cm7", "mingus")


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
    if library == "pychord" and "11" in written:
        pytest.skip("pychord plays the 11th: see the test of its versions")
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


@pytest.mark.parametrize("library", ["tonal", "mingus"])
def test_a_suspended_chord_stays_one_without_its_altered_fifth(library):
    assert {n % 12 for n in resolve_chord("Csus4#5", library)} == {0, 5, 7}


@pytest.mark.parametrize(
    "symbol, intervals",
    [
        ("C7(9,13)", [0, 4, 7, 10, 14, 21]),
        ("C6(9,11)", [0, 4, 7, 9, 14, 17]),
        ("Cm6(9,11)", [0, 3, 7, 9, 14, 17]),
        ("C6/9", [0, 4, 7, 9, 14]),
        ("Cm6/9", [0, 3, 7, 9, 14]),
        ("Csus4#5", [0, 5, 8]),
        ("Cmaj7b5", [0, 4, 6, 11]),
        ("C7b5b9", [0, 4, 6, 10, 13]),
        ("C7#5#9", [0, 4, 8, 10, 15]),
        ("C7sus4b9", [0, 5, 7, 10, 13]),
        ("Cm9b5", [0, 3, 6, 10, 14]),
        ("Cm(9,11)", [0, 3, 7, 14, 17]),
        ("C7no5", [0, 4, 10]),
        ("C(no3,9)", [0, 7, 14]),
        ("Cmaj7(#11)/G", [7, 12, 16, 23, 30]),
        ("C7omit3", [0, 7, 10]),
        ("C7no1", [0, 4, 7, 10]),
        ("Cno3no5", [0, 4, 7]),
        ("C9(9,13)", [0, 4, 7, 10, 14, 21]),
        ("Cmaj7add2", [0, 2, 4, 7, 11]),
        ("C7(#9,b13)", [0, 4, 7, 10, 15, 20]),
        ("CM(no3)", [0, 7]),
        ("C13b9#9", [0, 4, 7, 10, 13, 15, 17, 21]),
        ("Abm", [8, 11, 15]),
        ("Db7", [1, 5, 8, 11]),
        ("Fdim", [5, 8, 11]),
        ("C#maj7", [1, 5, 8, 12]),
        ("Cb7", [11, 15, 18, 21]),
    ],
)
def test_every_version_of_pychord_plays_the_same_notes(symbol, intervals):
    """Before 1.6 it read no modifiers, and 1.4 and 1.5 have some notes an octave off."""
    assert resolve_chord(symbol, "pychord") == [48 + i for i in intervals]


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


@pytest.mark.parametrize("library", LIBRARIES)
@pytest.mark.parametrize(
    "written, as_",
    [
        ("Cb7", "B7"),
        ("E#m7", "Fm7"),
        ("B#7", "C7"),
        ("Fbmaj7", "Emaj7"),
        ("Fa7", "F7"),
        ("Fa#m7", "F#m7"),
        ("Dom7", "Cm7"),
        ("Do#", "C#"),
        ("Do7", "Ddim7"),
        ("Do7M", "Cmaj7"),
        ("Do9", "C9"),
        ("Do7sus4", "C7sus4"),
        ("Do#7", "C#7"),
        ("Do#9sus4", "C#9sus4"),
        ("Do69", "C69"),
        ("Do m7", "Cm7"),
        ("Do 7", "C7"),
        ("Rem7", "Dm7"),
        ("Sol7(b9)", "G7b9"),
        ("LaMI7", "Am7"),
        ("Sib7", "Bb7"),
        ("DO7", "C7"),
        ("FAm7", "Fm7"),
        ("Fa7/Mib", "F7/Eb"),
        ("C/Mi", "C/E"),
        ("G7/SI", "G7/B"),
    ],
)
def test_a_root_is_never_taken_for_another(library, written, as_):
    def pitches(symbol):
        return {n % 12 for n in resolve_chord(symbol, library)}

    assert pitches(written) == pitches(as_)


@pytest.mark.parametrize(
    "symbol, pitches",
    [
        ("CMI7", {0, 3, 7, 10}),
        ("C7b9#5", {0, 4, 8, 10}),
        ("C7(b9)", {0, 1, 4, 7, 10}),
        ("CmMaj7", {0, 3, 7, 11}),
        ("Cb7", {11, 3, 6, 9}),
        ("N", set()),
        ("n.c.", set()),
    ],
)
def test_the_built_in_engine_plays_the_chord_that_is_written(symbol, pitches):
    from accompy import generate_events

    piano = [e for e in generate_events(f"| {symbol} |") if e.channel == 1]
    # the piano plays four notes at most: a ninth's top note is left out
    played = {e.note % 12 for e in piano}
    assert played <= pitches and len(played) == min(4, len(pitches))


def test_the_converter_engine_keeps_the_length_of_a_waltz(monkeypatch, tmp_path):
    from accompy import Score
    from accompy.tools import make_converter_engine

    rendered = []
    monkeypatch.setattr(
        "accompy.pipeline.chords_to_audio", lambda cs, **_: rendered.append(cs)
    )
    score = Score([["C"], ["F", "G"]], time_signature=(3, 4))
    make_converter_engine()(score, tmp_path / "a.wav", repeats=2)
    assert rendered[0].chords == [("C", 3.0), ("F", 1.5), ("G", 1.5)] * 2
    assert rendered[0].time_signature == (3, 4)


@pytest.mark.parametrize("library", ["pychord", "music21"])
@pytest.mark.parametrize(
    "symbols, altered",
    [
        (["C7sus4b9", "C7b9sus4", "C7b9sus", "C7sus(b9)"], {1, 7}),
        (["C7sus4b13", "C7b13sus4", "C7b13sus", "C7sus(b13)"], {7, 8}),
        (["C7sus4#9", "C7#9sus4", "C7sus(#9)"], {3, 7}),
        (["C7sus4b9b13", "C7b9b13sus4", "C7sus(b9,b13)"], {1, 7, 8}),
        (["C7sus4#5", "C7#5sus4", "C+7sus"], {8}),
    ],
)
def test_a_suspended_seventh_keeps_what_is_altered(library, symbols, altered):
    played = [sorted(resolve_chord(symbol, library)) for symbol in symbols]
    assert {n % 12 for n in played[0]} == {0, 5, 10} | altered
    assert played == [played[0]] * len(symbols)


def test_a_suspended_ninth_keeps_its_ninth_beside_what_is_altered():
    for symbol in ("C9sus4b13", "C9b13sus4", "C9sus(b13)"):
        assert {n % 12 for n in resolve_chord(symbol, "pychord")} == {0, 2, 5, 7, 8, 10}


@pytest.mark.parametrize("library", ["pychord", "music21"])
def test_a_suspended_seventh_on_a_flat_root_keeps_its_flat_ninth(library):
    assert {n % 12 for n in resolve_chord("Bb7b9sus4", library)} == {10, 3, 5, 8, 11}


@pytest.mark.parametrize(
    "symbol, bass",
    [
        ("D7b9/F", 5),
        ("Db9/E", 4),
        ("Db7b9sus4/F", 5),
        ("C7b13sus4/Eb", 3),
        ("Cm7b5/Bb", 10),
        ("Eb11/A", 9),
        ("C/E", 4),
        ("Dm7/G", 7),
        ("C/B#", 0),  # music21 doubles these two at the same pitch
        ("C5/G", 7),
    ],
)
def test_the_written_bass_is_the_lowest_note_with_music21(symbol, bass):
    lowest, *others = resolve_chord(symbol, "music21")
    assert lowest % 12 == bass and lowest < min(others)
    assert lowest >= 28  # the low E of a bass guitar
    chord = {n % 12 for n in resolve_chord(symbol.partition("/")[0], "music21")}
    assert {n % 12 for n in others} | {bass} == chord | {bass}


def test_a_chord_whose_bass_is_already_lowest_is_left_where_music21_puts_it():
    assert resolve_chord("C/E", "music21") == [52, 55, 60]
    assert resolve_chord("Cmaj7", "music21") == [48, 52, 55, 59]
    assert resolve_chord("F#m7b5/E", "music21") == [28, 36, 42, 45]  # low, not too low
    assert CHORD_RESOLVERS["music21"]("") == []


@pytest.mark.parametrize("symbol, bass", [("F#m7b5/E", 4), ("Am7b5/G", 7), ("C/E", 4)])
def test_the_builtin_engine_plays_the_written_bass_with_music21(symbol, bass):
    from accompy.chord_resolution import music21_resolver
    from accompy.renderers.midi import chord_events

    assert music21_resolver("Cmaj7") == [36, 40, 43, 47]
    assert music21_resolver("Cmaj7", transpose=0) == [48, 52, 55, 59]
    notes = music21_resolver(symbol)
    assert notes[0] % 12 == bass and notes[0] == min(notes)
    events = chord_events(notes, style="rock")
    first = min((e for e in events if e.channel == 0), key=lambda e: e.time)
    assert first.note % 12 == bass


@pytest.mark.parametrize("meter", [(4, 4), (3, 4)])
def test_an_empty_bar_of_a_score_is_a_no_chord_bar(meter):
    score = Score([["C"], [], ["F", "G"], []], time_signature=meter)
    bar = float(meter[0])
    assert score.to_chord_sequence().chords == [
        ("C", bar),
        ("N.C.", bar),
        ("F", bar / 2),
        ("G", bar / 2),
        ("N.C.", bar),
    ]


@pytest.mark.parametrize(
    "engine",
    [
        "pychord+pretty_midi",
        "tonal+midiutil",
        "music21+pretty_midi",
        "builtin_accompaniment",
    ],
)
def test_a_chart_with_an_empty_bar_keeps_its_bars_in_each_engine(engine):
    chart = Score([["C"], [], ["F"]]).to_chord_sequence(tempo=120)
    midi = converter.get(ChordSequence, MidiData, engine)(chart)
    midi = MidiData(bytes_=midi.to_bytes(), tempo=120).to_pretty_midi()
    starts = [
        note.start
        for track in midi.instruments
        if not track.is_drum
        for note in track.notes
    ]
    bars = {int((start + 0.01) // 2.0) for start in starts}  # two seconds a bar
    assert bars == {0, 2}


def test_mma_is_given_the_empty_bar_of_a_chart():
    from accompy.base import AccompanimentConfig
    from accompy.main import _score_to_mma

    score = Score([["C"], [], ["F"]])
    config = AccompanimentConfig(repeats=1)
    by_way_of_a_sequence = score.to_chord_sequence().to_score()
    assert _score_to_mma(by_way_of_a_sequence, config) == _score_to_mma(score, config)


@pytest.mark.parametrize(
    "engine",
    [
        "pychord+pretty_midi",
        "tonal+midiutil",
        "music21+pretty_midi",
        "builtin_accompaniment",
    ],
)
@pytest.mark.parametrize(
    "measures, meter, seconds",
    [
        ([["C"], ["F"], []], (4, 4), 6.0),
        ([["C"], [], []], (3, 4), 4.5),
        ([["C", "N.C."]], (4, 4), 2.0),
        ([[], []], (3, 4), 3.0),
    ],
)
def test_a_silent_end_keeps_its_length_in_each_engine(engine, measures, meter, seconds):
    for tempo in (120, 60):
        chart = Score(measures, time_signature=meter).to_chord_sequence(tempo=tempo)
        midi = converter.get(ChordSequence, MidiData, engine)(chart)
        midi = MidiData(bytes_=midi.to_bytes(), tempo=tempo).to_pretty_midi()
        assert midi.get_end_time() == pytest.approx(seconds * 120 / tempo, abs=0.01)
        if engine == "builtin_accompaniment":
            (signature,) = midi.time_signature_changes
            assert (signature.numerator, signature.denominator) == meter


def test_the_builtin_engine_marks_only_a_silent_end_and_only_once():
    from accompy.midi_generators import chordseq_to_midi_builtin_accompaniment

    def played(measures):
        chart = Score(measures).to_chord_sequence(tempo=120)
        midi = chordseq_to_midi_builtin_accompaniment(chart, repeats=3)
        return midi.to_pretty_midi()

    midi = played([["C"], []])
    assert midi.get_end_time() == pytest.approx(12.0, abs=0.01)
    assert len(midi.text_events) == 1
    assert not played([[], ["C"]]).text_events


@pytest.mark.parametrize("chart", ["| C | | F |", "| C || F |", "| C |\n| F |"])
def test_an_empty_bar_of_a_chart_string_is_ignored(chart):
    from accompy.chord_parsers import (
        parse_nashville,
        parse_plain_text,
        parse_roman_numeral,
    )

    assert Score.from_string(chart).measures == [["C"], ["F"]]
    assert parse_plain_text(chart).symbols == ["C", "F"]
    assert len(parse_roman_numeral(chart.replace("C", "I").replace("F", "IV"))) == 2
    assert len(parse_nashville(chart.replace("C", "1").replace("F", "4"))) == 2
    silent = chart.replace("| |", "| N.C. |")
    assert len(Score.from_string(silent).measures) == (2 if silent == chart else 3)
