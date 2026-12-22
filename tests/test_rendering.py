"""Tests for accompy.rendering — chord rendering pipeline."""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from accompy.rendering import (
    _bar_signature,
    _build_prompt,
    _compute_n_loops,
    _ensure_chord_sequence,
    _format_instruments,
    _make_artifact_key,
    _get_audio_path,
    _default_store,
    chord_beats,
    render_chords,
    render_chords_batch,
)
from accompy.converters import ChordSequence


# ---------------------------------------------------------------------------
# _compute_n_loops
# ---------------------------------------------------------------------------


class TestComputeNLoops:
    def test_explicit_n_loops(self):
        assert _compute_n_loops(16, 100, n_loops=5) == 5

    def test_explicit_n_loops_minimum_one(self):
        assert _compute_n_loops(16, 100, n_loops=0) == 1

    def test_max_seconds(self):
        # 16 beats at 100 bpm = 9.6s per pass → 100/9.6 = 10.4 → 10
        assert _compute_n_loops(16, 100, max_seconds=100) == 10

    def test_default_max_seconds(self):
        # 16 beats at 100 bpm = 9.6s per pass → 210/9.6 = 21.875 → 21
        assert _compute_n_loops(16, 100) == 21

    def test_minimum_one_loop(self):
        # max_seconds very small, but minimum is 1
        assert _compute_n_loops(16, 100, max_seconds=1) == 1

    def test_short_progression(self):
        # 4 beats at 120 bpm = 2s per pass → 210/2 = 105
        assert _compute_n_loops(4, 120) == 105

    def test_zero_beats(self):
        assert _compute_n_loops(0, 100) == 1


# ---------------------------------------------------------------------------
# _format_instruments / _build_prompt
# ---------------------------------------------------------------------------


class TestFormatInstruments:
    def test_empty(self):
        assert _format_instruments([]) == ""

    def test_single(self):
        assert _format_instruments(["piano"]) == "piano"

    def test_two(self):
        assert _format_instruments(["piano", "bass"]) == "piano and bass"

    def test_three(self):
        assert (
            _format_instruments(["piano", "bass", "drums"])
            == "piano, bass, and drums"
        )

    def test_four(self):
        assert (
            _format_instruments(["piano", "bass", "drums", "guitar"])
            == "piano, bass, drums, and guitar"
        )


class TestBuildPrompt:
    def test_default_template(self):
        result = _build_prompt(
            "{genre} backing track with {instruments}",
            "jazz",
            ["piano", "bass", "drums"],
        )
        assert result == "jazz backing track with piano, bass, and drums"

    def test_custom_template(self):
        result = _build_prompt(
            "A {genre} song featuring {instruments}",
            "funk",
            ["guitar", "bass"],
        )
        assert result == "A funk song featuring guitar and bass"


# ---------------------------------------------------------------------------
# _make_artifact_key
# ---------------------------------------------------------------------------


class TestMakeArtifactKey:
    def test_deterministic(self):
        k1 = _make_artifact_key(
            "Dm7|G7", bpm=100, transpose=0, skeleton="whole_note", n_loops=5
        )
        k2 = _make_artifact_key(
            "Dm7|G7", bpm=100, transpose=0, skeleton="whole_note", n_loops=5
        )
        assert k1 == k2

    def test_different_bpm(self):
        k1 = _make_artifact_key(
            "C|Am", bpm=100, transpose=0, skeleton="whole_note", n_loops=1
        )
        k2 = _make_artifact_key(
            "C|Am", bpm=120, transpose=0, skeleton="whole_note", n_loops=1
        )
        assert k1 != k2

    def test_suffix(self):
        k = _make_artifact_key(
            "C|Am", bpm=100, transpose=0, skeleton="whole_note", n_loops=1
        )
        assert k.endswith(".wav")

    def test_mp3_suffix(self):
        k = _make_artifact_key(
            "C|Am",
            bpm=100,
            transpose=0,
            skeleton="whole_note",
            n_loops=1,
            genre="jazz",
            suffix=".mp3",
        )
        assert k.endswith(".mp3")

    def test_contains_bpm(self):
        k = _make_artifact_key(
            "C|Am", bpm=100, transpose=0, skeleton="whole_note", n_loops=1
        )
        assert "100bpm" in k

    def test_transpose_in_key(self):
        k = _make_artifact_key(
            "C|Am", bpm=100, transpose=5, skeleton="whole_note", n_loops=1
        )
        assert "t+5" in k

    def test_filesystem_safe(self):
        k = _make_artifact_key(
            "C#m7|Gb7", bpm=100, transpose=-3, skeleton="tresillo", n_loops=2,
            genre="lofi chill hop", instruments=["upright bass", "drums"],
        )
        # No characters that would break a filename
        assert "/" not in k
        assert "\\" not in k
        assert ":" not in k


# ---------------------------------------------------------------------------
# _ensure_chord_sequence
# ---------------------------------------------------------------------------


class TestEnsureChordSequence:
    def test_from_string(self):
        cs = _ensure_chord_sequence("| C | Am | F | G |", bpm=120)
        assert isinstance(cs, ChordSequence)
        assert cs.tempo == 120
        assert len(cs) >= 4

    def test_from_chord_sequence(self):
        original = ChordSequence([("Dm7", 4.0), ("G7", 4.0)], tempo=80)
        cs = _ensure_chord_sequence(original, bpm=140)
        assert cs.tempo == 140
        assert cs.chords == original.chords

    def test_from_score(self):
        from accompy.base import Score

        score = Score.from_string("| Dm7 | G7 | C^7 |")
        cs = _ensure_chord_sequence(score, bpm=160)
        assert isinstance(cs, ChordSequence)
        assert cs.tempo == 160

    def test_from_tuples(self):
        cs = _ensure_chord_sequence(
            [("C", 4.0), ("Am", 4.0), ("F", 4.0)], bpm=100
        )
        assert isinstance(cs, ChordSequence)


class TestTimeSignature:
    chart = "| C | G | Am | F |"

    def test_default_is_four_four(self):
        assert chord_beats(self.chart) == 16.0
        assert chord_beats(self.chart, rhythmic_skeleton="whole_note") == 16.0

    def test_explicit_time_signature(self):
        assert chord_beats(self.chart, time_signature=(3, 4)) == 12.0

    def test_waltz_skeleton_makes_three_beat_bars(self):
        assert chord_beats(self.chart, rhythmic_skeleton="waltz_whole") == 12.0
        assert (
            chord_beats(self.chart, rhythmic_skeleton="waltz_whole", time_signature=(4, 4))
            == 16.0
        )

    def test_bpm_does_not_change_beats(self):
        assert chord_beats(self.chart, bpm=60) == chord_beats(self.chart, bpm=200)

    def test_inputs_with_their_own_signature_keep_it(self):
        from accompy.base import Score

        score = Score.from_string(self.chart, time_signature=(3, 4))
        assert chord_beats(score, rhythmic_skeleton="whole_note") == 12.0
        assert chord_beats(score, time_signature=(4, 4)) == 16.0
        cs = ChordSequence([("C", 4.0), ("G", 4.0)])
        assert chord_beats(cs, time_signature=(3, 4)) == 8.0
        assert _ensure_chord_sequence(cs, time_signature=(3, 4)).time_signature == (3, 4)

    def test_pairs_keep_their_durations(self):
        pairs = [("C", 4), ("G", 4)]
        assert chord_beats(pairs) == 8.0
        assert chord_beats(pairs, rhythmic_skeleton="waltz_whole") == 8.0
        assert chord_beats(pairs, time_signature=(3, 4)) == 8.0
        cs = _ensure_chord_sequence(pairs, time_signature=(3, 4))
        assert [d for _, d in cs.chords] == [4.0, 4.0]

    def test_pairs_of_any_length_are_kept_and_so_is_the_signature(self):
        # review of #31: pairs were regrouped into 4-beat bars, and a given signature dropped
        pairs = [("C", 3), ("G", 3), ("Am", 1.5), ("F", 1.5)]
        assert chord_beats(pairs) == 9.0
        cs = _ensure_chord_sequence(pairs, time_signature=(3, 4))
        assert cs.chords == [("C", 3.0), ("G", 3.0), ("Am", 1.5), ("F", 1.5)]
        assert cs.time_signature == (3, 4)

    def test_a_chordpro_or_musicgen_string_follows_the_given_signature(self):
        sheet = "[C]la la [G]la la\n[Am]la la [F]la la"
        assert chord_beats(sheet, time_signature=(3, 4), rhythmic_skeleton="waltz_whole") == 12.0
        assert _ensure_chord_sequence(sheet, time_signature=(3, 4)).time_signature == (3, 4)
        assert chord_beats("C D:min G:7 C", time_signature=(3, 4)) == 12.0
        assert chord_beats(sheet) == 16.0  # 4/4 unchanged

    def test_an_explicit_beats_per_bar_still_holds_and_bad_pairs_are_refused(self):
        from accompy.chord_parsers import parse_chord_sheet

        assert parse_chord_sheet("[C]la [G]la", beats_per_bar=3).durations == [3.0, 3.0]
        assert parse_chord_sheet("C D:min", beats_per_bar=3).durations == [3.0, 3.0]
        for bad in ([("C", -2), ("G", 4)], [("C", True)]):
            with pytest.raises(ValueError):
                chord_beats(bad)
        with pytest.raises(ValueError):
            _ensure_chord_sequence([("C", 2)], time_signature="bad")

    @pytest.mark.parametrize(
        "bad", [(0, 4), (3,), "3-4", "", [3, "4"], 3, (3.0, 4), (True, 4)]
    )
    def test_bad_time_signature_raises(self, bad):
        with pytest.raises(ValueError, match="time_signature"):
            chord_beats(self.chart, time_signature=bad)

    def test_list_signature_is_read(self):
        assert chord_beats(self.chart, time_signature=[3, 4]) == 12.0

    def test_fractional_tuple_skeleton_keeps_four_beat_bars(self):
        assert _bar_signature("| C |", None, (1.5, 1.5)) == (3, 4)
        assert _bar_signature("| C |", None, (2, 1.5)) is None

    def test_six_eight_counts_six_beats_a_bar(self):
        # the first number is the beats of a bar, as Score.to_chord_sequence reads it
        assert chord_beats(self.chart, time_signature="6/8") == 24.0

    def test_signature_that_differs_from_the_skeleton_warns(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            with pytest.warns(UserWarning, match="regroup"):
                render_chords(
                    self.chart,
                    ai_enhance=False,
                    time_signature=(3, 4),
                    n_loops=1,
                    midi_audio_store=Files(d),
                    chords_to_midi_audio=_fake_chords_to_midi_audio,
                )

    def test_bar_signature_unknown_skeleton_raises(self):
        with pytest.raises(KeyError):
            _bar_signature("| C |", None, "no_such_skeleton")

    def test_artifact_key_tells_signatures_apart(self):
        kw = dict(bpm=100, transpose=0, skeleton="whole_note", n_loops=1)
        four = _make_artifact_key("C", time_signature=(4, 4), **kw)
        assert four == _make_artifact_key("C", **kw)  # 4/4 keys are unchanged
        three = _make_artifact_key("C", time_signature=(3, 4), **kw)
        assert three != four and "ts3-4" in three

    def test_render_uses_the_signature(self):
        seen = {}

        def fake(cs, *, bpm):
            seen["beats"] = cs.total_beats
            return _fake_chords_to_midi_audio(cs, bpm=bpm)

        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            render_chords(
                self.chart,
                ai_enhance=False,
                rhythmic_skeleton="waltz_whole",
                n_loops=1,
                midi_audio_store=Files(d),
                chords_to_midi_audio=fake,
            )
        assert seen["beats"] == 12.0


# ---------------------------------------------------------------------------
# _get_audio_path
# ---------------------------------------------------------------------------


class TestGetAudioPath:
    def test_with_dol_files(self):
        from dol import Files

        with tempfile.TemporaryDirectory() as d:
            store = Files(d)
            store["test.wav"] = b"audio data"
            path = _get_audio_path(store, "test.wav")
            assert path.endswith("test.wav")
            assert Path(path).exists()

    def test_with_plain_dict(self):
        store = {"test.wav": b"audio data"}
        path = _get_audio_path(store, "test.wav")
        assert Path(path).exists()
        assert Path(path).read_bytes() == b"audio data"


# ---------------------------------------------------------------------------
# _default_store
# ---------------------------------------------------------------------------


class TestDefaultStore:
    def test_creates_store(self):
        store = _default_store("test_rendering")
        assert hasattr(store, "__getitem__")
        assert hasattr(store, "__setitem__")

    def test_write_and_read(self):
        store = _default_store("test_rendering")
        key = "_test_artifact.wav"
        try:
            store[key] = b"test data"
            assert store[key] == b"test data"
            assert key in store
        finally:
            if key in store:
                del store[key]


# ---------------------------------------------------------------------------
# Helpers for mocking audio rendering
# ---------------------------------------------------------------------------


def _fake_chords_to_midi_audio(cs, *, bpm=120, **kwargs):
    """Return a minimal AudioData without needing FluidSynth."""
    import numpy as np
    from accompy.converters import AudioData

    sr = 44100
    duration = cs.total_beats * 60.0 / bpm
    samples = int(sr * duration)
    # Generate a simple sine wave so the WAV bytes are valid
    t = np.linspace(0, duration, samples, dtype=np.float32)
    waveform = 0.5 * np.sin(2 * np.pi * 440 * t)
    return AudioData(waveform=waveform, sr=sr)


# ---------------------------------------------------------------------------
# render_chords (without AI)
# ---------------------------------------------------------------------------


class TestRenderChordsNoAI:
    def test_basic(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            path = render_chords(
                "| C | Am | F | G |",
                ai_enhance=False,
                bpm=120,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert Path(path).exists()
            assert Path(path).stat().st_size > 0

    def test_with_skeleton(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            path = render_chords(
                "| C | Am | F | G |",
                ai_enhance=False,
                rhythmic_skeleton="half_notes",
                bpm=120,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert Path(path).exists()

    def test_with_transpose(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            path = render_chords(
                "| C | Am | F | G |",
                ai_enhance=False,
                transpose=5,
                bpm=120,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert Path(path).exists()

    def test_caches_result(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            kwargs = dict(
                ai_enhance=False,
                bpm=120,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            path1 = render_chords("| C | Am |", **kwargs)
            keys_before = list(store)
            path2 = render_chords("| C | Am |", **kwargs)
            keys_after = list(store)
            assert path1 == path2
            assert keys_before == keys_after

    def test_persists_midi(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            from dol import Files

            audio_store = Files(d1)
            midi_store = Files(d2)
            render_chords(
                "| C | Am |",
                ai_enhance=False,
                bpm=120,
                n_loops=1,
                midi_audio_store=audio_store,
                midi_store=midi_store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            midi_keys = list(midi_store)
            assert len(midi_keys) == 1
            assert midi_keys[0].endswith(".mid")
            # Verify it's valid MIDI (starts with MThd)
            assert midi_store[midi_keys[0]][:4] == b"MThd"


# ---------------------------------------------------------------------------
# render_chords (with mocked AI)
# ---------------------------------------------------------------------------


class TestRenderChordsWithAI:
    def test_custom_enhance_callable(self):
        fake_audio = b"fake enhanced mp3 bytes"

        def fake_enhance(audio_path, prompt, **kwargs):
            assert Path(audio_path).exists()
            assert "jazz" in prompt
            return fake_audio

        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            from dol import Files

            path = render_chords(
                "| C | Am |",
                ai_enhance=fake_enhance,
                bpm=120,
                n_loops=1,
                midi_audio_store=Files(d1),
                enhanced_audio_store=Files(d2),
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert Path(path).exists()
            assert Path(path).read_bytes() == fake_audio

    def test_default_never_enhances(self):
        """The paid AI step is opt-in: a default call must not reach the enhancer."""
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            from dol import Files

            with patch("accompy.rendering._suno_enhance") as suno:
                path = render_chords(
                    "| C | Am |",
                    bpm=120,
                    n_loops=1,
                    midi_audio_store=Files(d1),
                    enhanced_audio_store=Files(d2),
                    chords_to_midi_audio=_fake_chords_to_midi_audio,
                )
            suno.assert_not_called()
            assert Path(path).exists()

    def test_own_enhancer_counts_as_opting_in(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            from dol import Files

            path = render_chords(
                "| C | Am |",
                bpm=120,
                n_loops=1,
                midi_audio_store=Files(d1),
                enhanced_audio_store=Files(d2),
                chords_to_midi_audio=_fake_chords_to_midi_audio,
                audio_to_enhanced_audio=lambda audio_path, prompt, **kw: b"mine",
            )
            assert Path(path).read_bytes() == b"mine"

    def test_arioso_not_installed(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            from dol import Files

            with patch.dict("sys.modules", {"arioso": None, "arioso.registry": None}):
                with pytest.raises(ImportError, match="arioso"):
                    render_chords(
                        "| C | Am |",
                        ai_enhance=True,
                        bpm=120,
                        n_loops=1,
                        midi_audio_store=Files(d1),
                        enhanced_audio_store=Files(d2),
                        chords_to_midi_audio=_fake_chords_to_midi_audio,
                    )


# ---------------------------------------------------------------------------
# render_chords_batch
# ---------------------------------------------------------------------------


class TestCacheKeys:
    """A custom step or a changed enhancement setting never reuses another's render."""

    @staticmethod
    def _render(stores, **kwargs):
        midi, enhanced = stores
        return render_chords(
            "| C |", n_loops=1, midi_audio_store=midi, enhanced_audio_store=enhanced, **kwargs
        )

    def test_custom_renderers_and_enhancement_settings_get_their_own_keys(self, monkeypatch):
        from functools import partial

        monkeypatch.setattr(
            "accompy.rendering._get_audio_path", lambda store, key: key
        )

        class Audio:
            def to_wav_bytes(self):
                return b"wav"

        def first(cs, **kw):
            return Audio()

        def second(cs, **kw):
            return Audio()

        def enhance(path, prompt, **kw):
            return b"mp3"

        class Enhancer:
            def __init__(self, voice):
                self.voice = voice

            def run(self, path, prompt, **kw):
                return b"mp3"

            __call__ = run

        stores = ({}, {})
        for renderer in (first, second):
            self._render(stores, chords_to_midi_audio=renderer)
        assert len(stores[0]) == 2

        base = dict(chords_to_midi_audio=first, audio_to_enhanced_audio=enhance)
        variants = [
            {},
            dict(model="V4_5"),
            dict(suno_mode="extend"),
            dict(prompt_template="{genre} only"),
            dict(audio_weight=0.5),
            dict(style_weight=0.9),
            dict(weirdness=0.3),
            dict(instrumental=False),
            dict(audio_to_enhanced_audio=partial(enhance, extra=1)),
            dict(audio_weight=None),
            dict(audio_to_enhanced_audio=Enhancer("a").run),
            dict(audio_to_enhanced_audio=Enhancer("b").run),
            dict(audio_to_enhanced_audio=Enhancer("a")),
            dict(audio_to_enhanced_audio=Enhancer("b")),
        ]
        for variant in variants:
            self._render(stores, **{**base, **variant})
        assert len(stores[1]) == len(variants)
        # the waiting settings do not change the audio, so they reuse it
        self._render(stores, timeout=5.0, poll_interval=1.0, **base)
        assert len(stores[1]) == len(variants)

    def test_default_enhanced_key_is_unchanged(self, monkeypatch):
        monkeypatch.setattr("accompy.rendering._get_audio_path", lambda store, key: key)
        monkeypatch.setattr("accompy.rendering._suno_enhance", lambda *a, **k: b"mp3")

        class Audio:
            def to_wav_bytes(self):
                return b"wav"

        monkeypatch.setattr("accompy.pipeline.chords_to_audio", lambda *a, **k: Audio())
        stores = ({}, {})
        self._render(stores, ai_enhance=True)
        expected = _make_artifact_key(
            "C",
            bpm=100,
            transpose=0,
            skeleton="whole_note",
            n_loops=1,
            genre="jazz",
            instruments=["piano", "bass", "drums"],
            suffix=".mp3",
            time_signature=(4, 4),
        )
        assert list(stores[1]) == [expected]


class TestRenderChordsBatch:
    def test_basic(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            configs = [
                dict(chords="| C | Am |"),
                dict(chords="| Dm7 | G7 |"),
            ]
            paths = render_chords_batch(
                configs,
                ai_enhance=False,
                bpm=120,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert len(paths) == 2
            assert all(Path(p).exists() for p in paths)

    def test_shared_kwargs_overridden(self):
        with tempfile.TemporaryDirectory() as d:
            from dol import Files

            store = Files(d)
            configs = [
                dict(chords="| C | Am |", bpm=100),
                dict(chords="| C | Am |", bpm=120),
            ]
            paths = render_chords_batch(
                configs,
                ai_enhance=False,
                bpm=80,
                n_loops=1,
                midi_audio_store=store,
                chords_to_midi_audio=_fake_chords_to_midi_audio,
            )
            assert len(paths) == 2
            assert paths[0] != paths[1]

    def test_missing_chords_raises(self):
        with pytest.raises(ValueError, match="missing.*chords"):
            render_chords_batch([dict(bpm=100)], ai_enhance=False)


def test_cache_keys_tell_chord_lengths_apart_and_whole_bar_charts_keep_theirs():
    """The MIDI-audio key names the chords and, for a chord that is not one whole bar, its length."""
    import hashlib

    from accompy.rendering import render_chords

    class _Audio:
        def to_wav_bytes(self):
            return b"x"

    def key(chords, **kw):
        store = {}
        render_chords(chords, n_loops=1, ai_enhance=False, midi_audio_store=store, enhanced_audio_store={},
                      chords_to_midi_audio=lambda cs, **k: _Audio(), rhythmic_skeleton="whole_note", **kw)
        (k,) = store
        return k

    assert key([("C", 3), ("G", 3)]) != key([("C", 2), ("G", 2)])
    assert key("| C G | Am F |") != key("| C | G | Am F |")
    assert key("C G:7") != key([("C", 4), ("G", 7)])  # a MusicGen symbol holds ":"
    assert key([("C", 1 / 3)]) != key([("C", 0.333333)])
    assert key("| C | G |").startswith(hashlib.sha256(b"C|G").hexdigest()[:8])  # as before this change


def test_the_parsers_label_the_bar_they_read_in():
    from accompy.chord_parsers import parse_chord_sheet, parse_chordpro

    assert parse_chordpro("[C]la [G]la", beats_per_bar=3).time_signature == (3, 4)
    assert parse_chord_sheet("| C | G |", beats_per_bar=3).durations == [3.0, 3.0]
    for sheet in ("C:maj,G:maj D", "[C]la [G]la"):  # a signature as "3/4", as render_chords takes it
        assert parse_chord_sheet(sheet, time_signature="3/4").time_signature == (3, 4)
    assert parse_chordpro("[C]la [G]la", time_signature="3/4").durations == [3.0, 3.0]
    with pytest.raises(ValueError):
        parse_chordpro("[C]la", time_signature="3-4")


def test_every_parser_checks_a_time_signature_and_takes_any_whole_number():
    """A signature is checked the same way everywhere: "3/4" and numpy ints are taken, floats are not."""
    from accompy.chord_parsers import (
        check_time_signature,
        parse_chord_sheet,
        parse_plain_text,
    )

    np = pytest.importorskip("numpy")
    assert check_time_signature((np.int64(3), np.int64(4))) == (3, 4)
    assert all(type(n) is int for n in check_time_signature((np.int64(3), np.int32(4))))
    assert parse_chord_sheet("| C | G |", time_signature=(np.int64(3), np.int64(4))).durations == [3.0, 3.0]
    assert parse_plain_text("| C | G |", time_signature="3/4").durations == [3.0, 3.0]
    for bad in ((-3, 4), (3, 4, 1), (3.5, 4), (True, 4)):
        with pytest.raises(ValueError):
            parse_plain_text("| C | G |", time_signature=bad)


class TestArtifactKeySettings:
    """Different renders never share a cache key (accompy#39)."""

    def _key(self, **kw):
        from accompy.rendering import _make_artifact_key

        base = dict(bpm=100, transpose=0, skeleton="whole_note", n_loops=1)
        return _make_artifact_key("C", **{**base, **kw})

    def test_two_custom_skeletons_differ(self):
        assert self._key(skeleton=(1.5, 1.5, 1)) != self._key(skeleton=(2, 2))

    def test_settings_change_the_key_defaults_do_not(self):
        plain = self._key()
        assert self._key(settings=dict(resolver=None, sr=None)) == plain
        for changed in (dict(resolver="music21"), dict(soundfont="a.sf2"), dict(sr=22050)):
            assert self._key(settings=changed) != plain

    def test_default_render_key_is_unchanged(self, monkeypatch):
        """The key `render_chords` builds with default settings is the one earlier versions built."""
        monkeypatch.setattr(
            "accompy.pipeline.chords_to_audio",
            lambda cs, *, tempo=None, **kw: _fake_chords_to_midi_audio(cs, bpm=tempo),
        )
        store = {}
        render_chords(
            "| C | Am |",
            bpm=100,
            n_loops=1,
            midi_audio_store=store,
            enhanced_audio_store={},
        )
        assert list(store) == ["78390a01_100bpm_whole_note_1x.wav"]  # same on main before this change
