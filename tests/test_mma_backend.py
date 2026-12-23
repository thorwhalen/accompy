"""What reaches MMA, and what the built-in engine plays instead (MMA itself is faked)."""

import pytest

from accompy import AccompanimentConfig, Score, generate_accompaniment, main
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
    assert "Bass Volume 60" in lines
    assert not any(line.startswith("Drum Volume") for line in lines)


def test_the_time_signature_is_written_and_longer_grooves_are_cut():
    lines = mma_lines(time_signature=(3, 4), style="swing", repeats=2)
    assert "TimeSig 3/4" in lines and "Truncate 3 Count=4" in lines
    assert lines.index("TimeSig 3/4") > lines.index("Groove Swing")
    waltz = mma_lines(time_signature=(3, 4), style="waltz")
    assert "TimeSig 3/4" in waltz
    assert not any(line.startswith("Truncate") for line in waltz)


def test_mma_refuses_what_it_has_no_groove_for():
    with pytest.raises(ValueError, match="no MMA groove is set for the style 'mine'"):
        mma_lines(style="mine")
    with pytest.raises(ValueError, match="longer than the 'waltz' groove"):
        mma_lines(style="waltz", time_signature=(4, 4))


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
    config = AccompanimentConfig(instruments=dict.fromkeys(["drums", "bass", "piano"], False))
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
