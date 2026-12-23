"""FluidSynthBackend.render_to_file writes the file it is asked for and no other (no FluidSynth needed)."""

import errno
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


@pytest.fixture
def song(tmp_path):
    """An output that exists, alone in its folder."""
    song = tmp_path / "songs" / "song.mp3"
    song.parent.mkdir()
    song.write_bytes(b"mine")
    song.chmod(0o640)
    (tmp_path / "in.wav").write_bytes(b"w")
    return song


@pytest.mark.parametrize("program", ["ffmpeg", "pydub", "pydub, as ffmpeg has a bad format"])
def test_an_output_stays_until_the_new_one_is_complete(song, tmp_path, monkeypatch, program):
    def half(path, *_, **__):
        Path(path).write_bytes(b"half")
        raise RuntimeError("no space left")

    def run(cmd, **_):
        if program == "pydub":
            raise PermissionError("ffmpeg")  # there, but not to be executed
        if program != "ffmpeg":
            raise OSError(errno.ENOEXEC, "Exec format error")
        Path(cmd[-1]).write_bytes(b"half")
        raise subprocess.CalledProcessError(1, cmd, b"", b"no space left")

    segment = types.SimpleNamespace(from_wav=lambda _: types.SimpleNamespace(export=half))
    monkeypatch.setitem(sys.modules, "pydub", types.SimpleNamespace(AudioSegment=segment))
    monkeypatch.setattr(fluidsynth.subprocess, "run", run)
    with pytest.raises(RuntimeError, match=f"{program[:6].strip(',')} could not write song.mp3: no space left"):
        fluidsynth.convert_audio(tmp_path / "in.wav", song)
    assert [(p.name, p.read_bytes()) for p in song.parent.iterdir()] == [("song.mp3", b"mine")]


def test_a_complete_conversion_replaces_the_output(backend, song, tmp_path):
    mode = song.stat().st_mode
    fluidsynth.convert_audio(tmp_path / "in.wav", song)
    assert [(p.name, p.read_bytes()) for p in song.parent.iterdir()] == [("song.mp3", b".mp3:w")]
    assert song.stat().st_mode == mode
    fluidsynth.convert_audio(song, song)  # its own input
    assert song.read_bytes() == b".mp3:.mp3:w"


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need a right there")
def test_an_output_that_is_a_link_stays_one(backend, song, tmp_path):
    link = tmp_path / "link.mp3"
    link.symlink_to(song)
    fluidsynth.convert_audio(tmp_path / "in.wav", link)
    assert link.is_symlink() and song.read_bytes() == b".mp3:w"


@pytest.mark.skipif(sys.platform == "win32", reason="hard links and modes of POSIX")
def test_the_output_is_the_same_file_as_before(backend, song, tmp_path):
    other = tmp_path / "other.mp3"
    other.hardlink_to(song)
    folder = song.parent
    folder.chmod(0o555)  # the file may be written, the folder not
    before = song.stat()
    try:
        fluidsynth.convert_audio(tmp_path / "in.wav", song)
    finally:
        folder.chmod(0o755)
    after = song.stat()
    assert (after.st_ino, after.st_uid, after.st_mode) == (before.st_ino, before.st_uid, before.st_mode)
    assert other.read_bytes() == b".mp3:w"


def test_the_converter_is_given_the_name_of_the_output(backend, tmp_path, monkeypatch):
    asked, run = [], fluidsynth.subprocess.run
    monkeypatch.setattr(fluidsynth.subprocess, "run", lambda cmd, **k: (asked.extend(cmd), run(cmd, **k))[1])
    (tmp_path / "in.wav").write_bytes(b"w")
    (tmp_path / ".mp3").write_bytes(b"mine")  # all name and no suffix, for a Path
    fluidsynth.convert_audio(tmp_path / "in.wav", tmp_path / ".mp3")
    assert Path(asked[-1]).name == ".mp3" and (tmp_path / ".mp3").read_bytes() != b"mine"


def test_no_room_for_a_temporary_folder_is_named(backend, song, tmp_path, monkeypatch):
    def refuse(*_, **__):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(fluidsynth.tempfile, "TemporaryDirectory", refuse)
    with pytest.raises(RuntimeError, match="song.mp3 in: .*No space left"):
        fluidsynth.convert_audio(tmp_path / "in.wav", song)
    assert song.read_bytes() == b"mine"


def test_an_output_that_may_not_be_written_is_named(backend, song, tmp_path, monkeypatch):
    def refuse(*_):
        raise PermissionError("read-only")

    monkeypatch.setattr(fluidsynth.shutil, "copyfile", refuse)
    with pytest.raises(RuntimeError, match="Could not write song.mp3: read-only"):
        fluidsynth.convert_audio(tmp_path / "in.wav", song)
    assert song.read_bytes() == b"mine"


def test_a_render_that_fails_leaves_the_old_wav(backend, tmp_path, monkeypatch):
    def run(cmd, **_):
        Path(cmd[cmd.index("-F") + 1]).write_bytes(b"ha")
        raise subprocess.CalledProcessError(1, cmd, b"", b"no space left")

    take = tmp_path / "take.wav"
    take.write_bytes(b"mine")
    monkeypatch.setattr(fluidsynth.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="no space left"):
        backend.render_to_file(tmp_path / "in.mid", take)
    assert take.read_bytes() == b"mine"


def test_an_error_of_the_system_is_not_a_missing_ffmpeg(tmp_path, monkeypatch):
    def run(cmd, **_):
        raise OSError(errno.ENOMEM, "Cannot allocate memory")

    monkeypatch.setattr(fluidsynth.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="song.mp3: .*Cannot allocate memory"):
        fluidsynth.convert_audio(tmp_path / "in.wav", tmp_path / "song.mp3")


def test_without_a_converter_the_output_is_named(tmp_path, monkeypatch):
    def missing(*_, **__):
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setitem(sys.modules, "pydub", None)
    monkeypatch.setattr(fluidsynth.subprocess, "run", missing)
    with pytest.raises(RuntimeError, match="song.mp3: neither ffmpeg nor pydub"):
        fluidsynth.convert_audio(tmp_path / "in.wav", tmp_path / "song.mp3")


def test_a_dash_is_a_file_name_for_fluidsynth_too(backend, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    asked = []
    run = fluidsynth.subprocess.run
    monkeypatch.setattr(
        fluidsynth.subprocess, "run", lambda cmd, **k: (asked.extend(cmd), run(cmd, **k))[1]
    )
    assert backend.render_to_file(Path("-in.mid"), Path("-")) == Path("-")
    assert str(Path("-").absolute()) in asked and str(Path("-in.mid").absolute()) in asked
    asked.clear()
    backend.soundfont_path = Path("-x.sf2")
    backend.render_to_file(Path("-in.mid"), Path("-"))
    assert str(Path("-x.sf2").absolute()) in asked
    assert (tmp_path / "-").read_bytes() == b"rendered"
