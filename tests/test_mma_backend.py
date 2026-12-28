"""What reaches MMA, and what the built-in engine plays instead (MMA itself is faked)."""

import pytest

from accompy import AccompanimentConfig, Score, generate_accompaniment, main
from accompy.data_access import packaged_resource_json
from accompy.patterns import get_pattern_registry, register_style


def mma_lines(chords="| C | Am |", *, time_signature=(4, 4), **config):
    score = Score.from_string(chords, time_signature=time_signature)
    return main._score_to_mma(score, AccompanimentConfig(**config)).splitlines()


@pytest.fixture
def engine_of(monkeypatch, tmp_path):
    """The engine that plays a chart when MMA is installed."""
    played = []

    def fake(name):
        def generate(score, config, **_):
            played.append(name)
            path = tmp_path / f"{len(played)}-{name}.mid"
            path.write_bytes(b"")
            return path

        return generate

    monkeypatch.setattr(main, "_mma_available", lambda: True)
    monkeypatch.setattr(main, "_generate_via_mma", fake("mma"))
    monkeypatch.setattr(main, "generate_builtin_midi", fake("builtin"))

    def engine_of(chords="| C | Am |", **kwargs):
        out = tmp_path / "out.mid"
        generate_accompaniment(chords, output_path=out, **kwargs)
        return played[-1]

    return engine_of


@pytest.fixture
def registry(monkeypatch):
    """The global pattern registry, put back afterwards."""
    registry = get_pattern_registry()
    monkeypatch.setattr(registry, "_patterns", dict(registry._patterns))
    return registry


@pytest.mark.parametrize(
    "instruments, silenced",
    [
        ({"drums": False}, ["Drum"]),
        ({"bass": False}, ["Bass Walk"]),
        ({"piano": False}, ["Chord Arpeggio Scale Plectrum Aria Melody"]),
        ({"piano": False, "guitar": True}, []),
        ({}, []),
    ],
)
def test_a_disabled_instrument_is_silenced(instruments, silenced):
    lines = mma_lines(instruments=instruments)
    off = [line for line in lines if line.endswith(" Off")]
    assert off == [f"AllTracks {tracks} Off" for tracks in silenced]
    groove = lines.index("Groove Swing")
    assert all(lines.index(line) > groove for line in off)  # a groove turns tracks on


def test_the_volume_of_a_disabled_instrument_is_not_written():
    lines = mma_lines(instruments={"drums": False}, volumes={"drums": 0.5, "bass": 0.6})
    assert "AllTracks Bass Walk Volume 60%" in lines
    assert not any("Drum Volume" in line for line in lines)


def test_the_time_signature_is_written_and_longer_grooves_are_cut():
    lines = mma_lines(time_signature=(3, 4), style="swing", repeats=2)
    assert "TimeSig 3/4" in lines and "Truncate 3 Count=4" in lines
    assert lines.index("TimeSig 3/4") > lines.index("Groove Swing")
    waltz = mma_lines(time_signature=(3, 4), style="waltz")
    assert "TimeSig 3/4" in waltz
    assert not any(line.startswith("Truncate") for line in waltz)


@pytest.mark.parametrize(
    "chords, time_signature, style",
    [
        ("| C | Am |", (4, 4), "waltz"),  # longer than the groove's bar
        ("| C | Am |", (6, 8), "swing"),  # accompy's own beat there is the eighth
        ("| C D E F | G |", (3, 4), "swing"),  # more chords than beats
    ],
)
def test_a_meter_the_groove_cannot_have_leaves_it_as_it_is(
    chords, time_signature, style, engine_of
):
    lines = mma_lines(chords, time_signature=time_signature, style=style)
    assert not any(line.startswith(("TimeSig", "Truncate")) for line in lines)
    chart = Score.from_string(chords, time_signature=time_signature)
    assert engine_of(chart, style=style) == "builtin"
    assert engine_of(chart, style=style, backend="mma") == "mma"


def test_a_groove_the_user_chose_keeps_its_own_meter(monkeypatch, engine_of):
    grooves = {**main._get_groove_map(), "swing": "Jazz54", "mine": "Bebop"}
    monkeypatch.setattr(main, "_get_groove_map", lambda: grooves)
    lines = mma_lines(time_signature=(5, 4), style="swing")
    assert "Groove Jazz54" in lines
    assert not any(line.startswith(("TimeSig", "Truncate")) for line in lines)
    chart = Score.from_string("| C | Am |", time_signature=(5, 4))
    assert engine_of(chart, style="swing") == "mma"
    assert "Groove Bebop" in mma_lines(style="mine")


def test_patterns_registered_for_a_style_do_not_change_its_groove(registry):
    before = mma_lines(time_signature=(3, 4), style="waltz")
    register_style("waltz", **registry["swing"])
    assert mma_lines(time_signature=(3, 4), style="waltz") == before


def test_what_mma_fails_on_is_played_by_the_builtin_engine(engine_of, monkeypatch):
    def fail(score, config):
        raise RuntimeError("MMA failed: Illegal/Unknown chord name")

    monkeypatch.setattr(main, "_generate_via_mma", fail)
    with pytest.warns(UserWarning, match="Unknown chord name"):
        assert engine_of() == "builtin"
    with pytest.raises(RuntimeError, match="Unknown chord name"):
        engine_of(backend="mma")


def test_a_style_with_no_groove_is_swing_when_mma_is_asked_for():
    lines = mma_lines(style="mine", time_signature=(3, 4))
    assert "Groove Swing" in lines and "Truncate 3 Count=4" in lines


def test_a_stock_style_is_played_by_mma(engine_of):
    assert engine_of() == "mma"
    assert engine_of(use_mma=False) == "builtin"
    assert engine_of(backend="builtin") == "builtin"


@pytest.mark.parametrize("backend", [None, "auto"])
def test_the_builtin_engine_plays_what_mma_cannot(engine_of, registry, backend):
    from accompy.patterns import get_patterns

    rock = get_patterns("rock")
    register_style("mine", **rock)
    assert engine_of(style="mine", backend=backend) == "builtin"

    chart = Score.from_string("| C | Am |", time_signature=(5, 4))
    assert engine_of(chart, backend=backend) == "builtin"

    config = AccompanimentConfig(pattern_source=registry)
    assert engine_of(config=config, backend=backend) == "builtin"
    config = AccompanimentConfig(chord_resolver=lambda symbol: [60])
    assert engine_of(config=config, backend=backend) == "builtin"
    config = AccompanimentConfig(
        instruments=dict.fromkeys(["drums", "bass", "piano"], False)
    )
    assert engine_of(config=config, backend=backend) == "builtin"

    assert engine_of(style="swing", backend=backend) == "mma"
    register_style("swing", **rock)
    assert engine_of(style="swing", backend=backend) == "builtin"


def test_a_resolver_set_for_everything_is_heard(engine_of):
    from accompy.chord_resolution import get_chord_resolver, set_chord_resolver

    previous = get_chord_resolver()
    set_chord_resolver(lambda symbol: [60])
    try:
        assert engine_of() == "builtin"
        assert engine_of(backend="mma") == "mma"
    finally:
        set_chord_resolver(previous)
    assert engine_of() == "mma"


def bars(lines):
    """``{bar: what it plays}`` of the numbered lines."""
    numbered = (line.partition(" ") for line in lines if line[:1].isdigit())
    return {int(number): chords for number, _, chords in numbered}


@pytest.mark.parametrize(
    "chords, meter, expected",
    [
        ("| C Am | F |", (4, 4), ["C@1 Am@3", "F"]),
        ("| C Am F | G |", (4, 4), ["C@1 Am@3 F@4", "G"]),
        ("| C Am F G |", (4, 4), ["C@1 Am@2 F@3 G@4"]),
        ("| C Am | F |", (3, 4), ["C@1 Am@3", "F"]),
        ("| C Am F | G |", (3, 4), ["C@1 Am@2 F@3", "G"]),
        ("| C Am | F |", (2, 4), ["C@1 Am@2", "F"]),
        ("| C Am F G Em |", (4, 4), ["C@1 Am@1.8 F@2.6 G@3.4 Em@4.2"]),
    ],
)
def test_the_chords_of_a_bar_change_on_the_beats_of_the_builtin_engine(
    chords, meter, expected
):
    from accompy.renderers.midi import bar_chord_spans

    written = bars(mma_lines(chords, time_signature=meter, repeats=1))
    assert list(written.values()) == expected
    first = [c.partition("@")[2] for c in written[1].split()]
    starts = [start for start, _ in bar_chord_spans(meter[0], len(first))]
    assert [float(beat) - 1 for beat in first] == pytest.approx(starts)


def test_every_repeat_is_written_and_an_empty_bar_or_chord_is_silent():
    score = Score(measures=[["C", "A-"], [], ["", "C"]])
    lines = main._score_to_mma(score, AccompanimentConfig(repeats=2)).splitlines()
    once = ["C@1 Am@3", "z!", "z!@1 C@3"]
    assert list(bars(lines).values()) == once * 2 and list(bars(lines)) == [
        *range(1, 7)
    ]
    lines = main._score_to_mma(score, AccompanimentConfig(repeats=0)).splitlines()
    assert list(bars(lines).values()) == once


@pytest.mark.parametrize(
    "style, meter, expected",
    [("waltz", (4, 4), "C@1 Am@2 F@3"), ("swing", (6, 8), "C@1 Am@3 F@4")],
)
def test_no_chord_is_on_a_beat_the_groove_does_not_have(style, meter, expected):
    """MMA refuses it, when it is asked for with a chart in a longer meter."""
    lines = mma_lines("| C Am F |", time_signature=meter, style=style, repeats=1)
    assert bars(lines) == {1: expected}


def test_a_wav_of_a_groove_changes_chords_on_the_same_beats(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from accompy import tools
    from accompy.synthesis import fluidsynth

    sent = []

    def run(command, **_):
        sent.extend(open(command[1]).read().splitlines())

    monkeypatch.setattr(main, "_ensure_mma_grooves", lambda: None)
    monkeypatch.setattr(tools.subprocess, "run", run)
    synth = SimpleNamespace(render_to_file=lambda *a, **k: None)
    monkeypatch.setattr(fluidsynth, "FluidSynthBackend", lambda: synth)
    score = Score.from_string("| C Am | F G C |")
    tools.mma_score_to_wav(score, tmp_path / "out.wav", groove="Bebop", repeats=2)
    assert "Groove Bebop" in sent
    assert bars(sent) == {
        1: "C@1 Am@3",
        2: "F@1 G@3 C@4",
        3: "C@1 Am@3",
        4: "F@1 G@3 C@4",
    }


def test_the_volume_of_a_part_reaches_all_its_tracks():
    """A groove names its tracks (``Drum-Kick``): the type alone is another track."""
    lines = mma_lines(volumes={"drums": 0, "bass": 0.6, "piano": 0.5})
    assert "AllTracks Drum Volume 0%" in lines
    assert "AllTracks Bass Walk Volume 60%" in lines
    comping = "AllTracks Chord Arpeggio Scale Plectrum Aria Melody Volume 50%"
    assert comping in lines and lines.index(comping) > lines.index("Groove Swing")


def test_a_style_with_no_groove_has_the_bar_of_the_groove_it_gets(monkeypatch):
    grooves = {**main._get_groove_map(), "swing": "68March"}
    monkeypatch.setattr(main, "_get_groove_map", lambda: grooves)
    unknown = mma_lines("| C Am F |", time_signature=(6, 8), style="mine")
    assert unknown == mma_lines("| C Am F |", time_signature=(6, 8), style="swing")
    assert "Groove 68March" in unknown


def test_a_piano_and_a_guitar_are_as_loud_as_the_louder_one():
    """They are one part to MMA, and two volumes for it would multiply."""
    on = {"instruments": {"guitar": True}}
    lines = mma_lines(volumes={"piano": 0, "guitar": 0.29, "drums": -1}, **on)
    assert [line for line in lines if "Chord" in line and "Volume" in line] == [
        "AllTracks Chord Arpeggio Scale Plectrum Aria Melody Volume 29%"
    ]
    assert "AllTracks Drum Volume 0%" in lines


@pytest.mark.parametrize("error", [KeyboardInterrupt, FileNotFoundError])
def test_a_run_of_mma_that_is_cut_short_leaves_no_file(monkeypatch, tmp_path, error):
    def run(command, **_):
        open(command[3], "wb").close()
        raise error

    monkeypatch.setattr(main.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(main, "_ensure_mma_grooves", lambda: None)
    monkeypatch.setattr(main.subprocess, "run", run)
    absent = error is FileNotFoundError
    with pytest.raises(RuntimeError if absent else error):
        main._generate_via_mma(Score.from_string("| C |"), AccompanimentConfig())
    assert list(tmp_path.iterdir()) == []
    if absent:  # the folder for the temporary files, and not MMA
        monkeypatch.setattr(main.tempfile, "tempdir", str(tmp_path / "gone"))
        with pytest.raises(FileNotFoundError):
            main._generate_via_mma(Score.from_string("| C |"), AccompanimentConfig())


@pytest.mark.parametrize("fails", [False, True])
def test_mma_leaves_no_file_behind_but_its_midi(monkeypatch, tmp_path, fails):
    def run(command, **_):
        assert "Groove Swing" in open(command[1]).read()
        open(command[3], "wb").close()
        if fails:
            raise main.subprocess.CalledProcessError(1, command, stderr="no")

    monkeypatch.setattr(main.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(main, "_ensure_mma_grooves", lambda: None)
    monkeypatch.setattr(main.subprocess, "run", run)
    score, config = Score.from_string("| C |"), AccompanimentConfig()
    if fails:
        with pytest.raises(RuntimeError, match="no"):
            main._generate_via_mma(score, config)
        assert list(tmp_path.iterdir()) == []
    else:
        midi = main._generate_via_mma(score, config)
        assert list(tmp_path.iterdir()) == [midi]


def test_a_copy_of_the_first_groove_map_is_read_with_grooves_mma_has(monkeypatch):
    first = {"rock": "Rock", "funk": "Funk", "latin": "Latin", "mine": "Bebop"}
    monkeypatch.setattr("accompy.data_access.load_resource_json", lambda name: first)
    grooves = {"rock": "8Beat", "funk": "Funk1", "latin": "Salsa", "mine": "Bebop"}
    assert main._get_groove_map() == grooves
    # They are the packaged ones, so their bar is known: a chart in 3/4 cuts it.
    lines = mma_lines(time_signature=(3, 4), style="rock", repeats=1)
    assert "Groove 8Beat" in lines and "Truncate 3 Count=2" in lines


@pytest.mark.skipif(not main._mma_available(), reason="MMA is not installed")
@pytest.mark.parametrize("style", packaged_resource_json("groove_map.json"))
def test_mma_plays_every_mapped_style(monkeypatch, style):
    """Each part alone is heard, so the groove has it and its switch reaches it."""
    import mido

    grooves = packaged_resource_json("groove_map.json")
    monkeypatch.setattr(main, "_get_groove_map", lambda: grooves)
    parts = ("drums", "bass", "piano")
    for meter in [(3, 4)] if style == "waltz" else [(4, 4), (3, 4)]:
        score = Score.from_string("| C | F G | A- | G7 |", time_signature=meter)

        def notes(*playing):
            on = {part: part in playing for part in parts}
            config = AccompanimentConfig(style=style, instruments=on)
            path = main._generate_via_mma(score, config)
            midi = mido.MidiFile(str(path))
            path.unlink()
            return sum(m.type == "note_on" and m.velocity > 0 for m in midi)

        assert all(notes(part) for part in parts)
        with pytest.raises(RuntimeError, match="No data created"):
            notes()


@pytest.mark.parametrize("symbol", ["N.C.", "NC", "n", "(N.C.)", ""])
def test_a_no_chord_symbol_is_a_rest_to_mma(symbol):
    """MMA has no ``N.C.``: it refuses the whole file for one."""
    score = Score(measures=[["C"], [symbol], [symbol, "F"]])
    lines = main._score_to_mma(score, AccompanimentConfig(repeats=1)).splitlines()
    assert list(bars(lines).values()) == ["C", "z!", "z!@1 F@3"]


def test_a_chart_that_ends_in_silence_has_its_end_marked():
    """MMA's file otherwise ends with its last note, as the other engines' would."""

    def ends_marked(measures, repeats=1):
        score = Score(measures=measures)
        lines = main._score_to_mma(score, AccompanimentConfig(repeats=repeats))
        return lines.splitlines()[-1].startswith("MidiText ")

    assert ends_marked([["C"], []]) and ends_marked([["C", "N.C."]], repeats=2)
    assert not ends_marked([["C"], [], ["F"]]) and not ends_marked([])


def test_a_chart_of_silence_alone_needs_no_mma(monkeypatch):
    """MMA writes no file for one."""
    import shutil

    from accompy.midi_generators import chordseq_to_midi_mma

    monkeypatch.setattr(shutil, "which", lambda name: name)
    chart = Score([[], ["N.C."]], time_signature=(3, 4)).to_chord_sequence(tempo=90)
    midi = chordseq_to_midi_mma(chart, repeats=2).to_pretty_midi()
    assert midi.get_end_time() == pytest.approx(12 * 60 / 90, abs=0.01)
    (signature,) = midi.time_signature_changes
    assert (signature.numerator, signature.denominator) == (3, 4)


def test_mmas_own_rest_is_passed_on_as_it_is():
    assert list(bars(mma_lines("| C | z |", repeats=1)).values()) == ["C", "z"]


@pytest.mark.skipif(not main._mma_available(), reason="MMA is not installed")
def test_mma_plays_no_drums_in_a_silent_bar_and_keeps_its_beats():
    import mido

    score = Score([["C"], [], ["N.C.", "F"], [], []])
    path = main._generate_via_mma(score, AccompanimentConfig(tempo=120, repeats=1))
    midi = mido.MidiFile(str(path))
    path.unlink()
    now, played = 0.0, set()
    for message in midi:
        now += message.time
        if message.type == "note_on" and message.velocity:
            played.add(int((now + 0.1) // 1))  # half bars, one second each
    assert played == {0, 1, 5}
    assert midi.length == pytest.approx(10, abs=0.05)
