"""FluidSynthBackend.render_to_file writes the file it is asked for and no other (no FluidSynth needed)."""

import subprocess
import sys
import types
from pathlib import Path

import pytest

from accompy.synthesis import fluidsynth
from accompy.synthesis.fluidsynth import FluidSynthBackend


@pytest.fixture
def backend(monkeypatch, tmp_path):
    """A backend whose two programs are stand-ins that copy a marker into their output."""

    def run(cmd, **_):
        if cmd[0] == "fluidsynth":
            Path(cmd[cmd.index("-F") + 1]).write_bytes(b"rendered")
        else:
            source, target = Path(cmd[cmd.index("-i") + 1]), Path(cmd[-1])
            target.write_bytes(target.suffix.encode() + b":" + source.read_bytes())
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(fluidsynth.subprocess, "run", run)
    return FluidSynthBackend(soundfont_path=tmp_path / "invented.sf2")


@pytest.mark.parametrize("suffix", [".mp3", ".flac", ".MP3", ".ogg"])
def test_a_converted_render_writes_only_its_output(backend, tmp_path, suffix):
    folder = tmp_path / "songs"
    folder.mkdir()
    (folder / "song.wav").write_bytes(b"mine")
    out = backend.render_to_file(tmp_path / "in.mid", folder / f"song{suffix}")
    assert out.read_bytes() == suffix.encode() + b":rendered"
    assert (folder / "song.wav").read_bytes() == b"mine"
    assert sorted(p.name for p in folder.iterdir()) == sorted(["song.wav", f"song{suffix}"])


@pytest.mark.parametrize("name", ["song.wav", "song.WAV", "song"])
def test_a_wav_is_rendered_straight_to_its_output(backend, tmp_path, name):
    folder = tmp_path / "songs"
    folder.mkdir()
    out = backend.render_to_file(tmp_path / "in.mid", folder / name)
    assert out.read_bytes() == b"rendered"
    assert [p.name for p in folder.iterdir()] == [name]


def test_a_format_the_converter_does_not_know_is_named(tmp_path, monkeypatch):
    def run(cmd, **_):
        raise subprocess.CalledProcessError(1, cmd, b"", b"unknown format")

    monkeypatch.setattr(fluidsynth.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="song.v2: unknown format"):
        fluidsynth.convert_audio(tmp_path / "in.wav", tmp_path / "song.v2")


def test_a_failed_conversion_leaves_the_folder_as_it_was(backend, tmp_path, monkeypatch):
    folder = tmp_path / "songs"
    folder.mkdir()
    (folder / "song.wav").write_bytes(b"mine")

    def refuse(*_):
        raise RuntimeError("no converter")

    monkeypatch.setattr(fluidsynth, "convert_audio", refuse)
    with pytest.raises(RuntimeError, match="no converter"):
        backend.render_to_file(tmp_path / "in.mid", folder / "song.mp3")
    assert [(p.name, p.read_bytes()) for p in folder.iterdir()] == [("song.wav", b"mine")]


def test_a_failed_conversion_without_ffmpeg_is_named_too(tmp_path, monkeypatch):
    def missing(*_, **__):
        raise FileNotFoundError("ffmpeg")

    segment = types.SimpleNamespace(from_wav=lambda _: types.SimpleNamespace(export=missing))
    monkeypatch.setitem(sys.modules, "pydub", types.SimpleNamespace(AudioSegment=segment))
    monkeypatch.setattr(fluidsynth.subprocess, "run", missing)
    with pytest.raises(RuntimeError, match="could not write song.mp3"):
        fluidsynth.convert_audio(tmp_path / "in.wav", tmp_path / "song.mp3")


def test_a_name_that_starts_with_a_dash_is_a_file(backend, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    asked = []
    run = fluidsynth.subprocess.run
    monkeypatch.setattr(
        fluidsynth.subprocess, "run", lambda cmd, **k: (asked.append(cmd[-1]), run(cmd, **k))[1]
    )
    (tmp_path / "in.wav").write_bytes(b"w")
    fluidsynth.convert_audio(Path("in.wav"), Path("-x.mp3"))
    assert asked == [str(tmp_path / "-x.mp3")]
