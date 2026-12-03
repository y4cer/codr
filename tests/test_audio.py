"""Audio continuity, old saves and worker failure/restart without audible output."""

import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from codr.audio import AudioPlayer
from codr.model import State
from codr.synthesis import GAINS, Mixer, RATE


class SoundStateTests(unittest.TestCase):
    def test_old_saves_default_to_quiet_preferences(self):
        state = State.from_dict({"version": 2})
        self.assertEqual((state.audio_preset, state.audio_volume), (0, 50))
        self.assertFalse(hasattr(state, "audio_enabled"))
        state = State.from_dict({"version": 2, "audio_preset": 2, "audio_volume": 73})
        self.assertEqual((state.audio_preset, state.audio_volume), (2, 73))

    def test_invalid_settings_are_rejected(self):
        for key, values in (("audio_preset", (-1, 3, True, 1.5)),
                            ("audio_volume", (-1, 101, False, float('nan'), "50"))):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    State.from_dict({"version": 2, key: value})


class SynthesisTests(unittest.TestCase):
    def test_output_is_independent_of_audio_buffer_boundaries(self):
        whole = Mixer(seed=17).render(3 * RATE, 0, 50, True)
        mixer = Mixer(seed=17)
        parts = []
        remaining = len(whole)
        while remaining:
            count = min(997, remaining)
            parts.append(mixer.render(count, 0, 50, True))
            remaining -= count
        np.testing.assert_allclose(np.concatenate(parts), whole, atol=1e-7)

    def test_approved_tone_frequencies_and_absolute_level(self):
        audio = Mixer(seed=18).render(5 * RATE, 0, 50, True)[3 * RATE:]
        spectrum = np.abs(np.fft.rfft(audio, axis=0))
        frequencies = np.fft.rfftfreq(len(audio), 1 / RATE)
        expected = 0.7 * 10 ** (7 / 20) * GAINS[0] * 0.5
        for channel, frequency in enumerate((215, 225)):
            peak = np.argmax(spectrum[:, channel])
            self.assertEqual(frequencies[peak], frequency)
            self.assertAlmostEqual(2 * spectrum[peak, channel] / len(audio), expected, delta=0.002)

    def test_switch_and_stop_remain_bounded_and_reach_silence(self):
        mixer = Mixer(seed=19)
        parts = [mixer.render(2 * RATE, 0, 100, True)]
        for preset in (2, 1, 2, 0):
            parts.append(mixer.render(RATE, preset, 100, True))
        parts.append(mixer.render(2 * RATE, 0, 100, False))
        audio = np.concatenate(parts)
        self.assertTrue(np.isfinite(audio).all())
        self.assertLess(float(np.max(np.abs(audio))), 0.5)
        self.assertTrue(mixer.silent)
        self.assertFalse(np.any(parts[-1][-RATE // 2:]))
        for texture in mixer.textures.values():
            self.assertLessEqual(len(texture.buffer), RATE)
            self.assertEqual(len(texture.tail), RATE)


class PlaybackTests(unittest.TestCase):
    def wait_for(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_stalled_output_stops_and_closes_without_filling_memory(self):
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
        started = threading.Event()
        pipeline, source, mixer = MagicMock(), MagicMock(), MagicMock()
        source.get_property.return_value = 65536
        pipeline.get_bus.return_value.pop_filtered.return_value = None
        mixer.silent = False
        mixer.render.side_effect = AssertionError("Full queue must not render")
        states = []

        def set_state(value):
            states.append(value)
            if value == Gst.State.PLAYING:
                started.set()
            return Gst.StateChangeReturn.SUCCESS

        pipeline.set_state.side_effect = set_state
        with (
            patch.object(Gst.Pipeline, "new", return_value=pipeline),
            patch.object(Gst.ElementFactory, "make",
                         side_effect=lambda name, *args: source if name == "appsrc" else MagicMock()),
            patch("codr.synthesis.Mixer", return_value=mixer),
        ):
            player = AudioPlayer(lambda: None, sink="fakesink")
            try:
                player.configure(enabled=True)
                self.assertTrue(started.wait(3))
                player.configure(enabled=False)
                self.wait_for(lambda: player.status == "Off", timeout=3)
                self.assertEqual(states, [Gst.State.PLAYING, Gst.State.NULL])
                started.clear()
                player.configure(enabled=True)
                self.assertTrue(started.wait(3))
                player.close()
                self.assertFalse(player._thread.is_alive())
                self.assertEqual(states, [Gst.State.PLAYING, Gst.State.NULL] * 2)
                self.assertIsNone(player.error)
                mixer.render.assert_not_called()
            finally:
                player.close()

    def test_no_autoplay_start_stop_restart_and_close(self):
        player = AudioPlayer(lambda: None, sink="fakesink")
        self.addCleanup(player.close)
        self.assertIsNone(player._thread)
        player.configure(preset=2, volume=35)
        self.assertIsNone(player._thread)
        player.configure(enabled=True)
        self.wait_for(lambda: player.status == "Playing" or player.error)
        self.assertIsNone(player.error)
        player.configure(enabled=False)
        self.wait_for(lambda: player.status == "Off")
        player.configure(enabled=True)
        self.wait_for(lambda: player.status == "Playing" or player.error)
        self.assertIsNone(player.error)
        player.close()
        self.assertFalse(player._thread.is_alive())

    def test_failed_output_can_retry_without_restarting_app(self):
        player = AudioPlayer(lambda: None, sink="codr-nonexistent-sink")
        self.addCleanup(player.close)
        player.configure(enabled=True)
        self.wait_for(lambda: player.error is not None)
        self.assertFalse(player.enabled)
        self.assertEqual(player.status, "Off")
        player.sink = "fakesink"
        player.configure(enabled=True)
        self.wait_for(lambda: player.status == "Playing" or player.error)
        self.assertIsNone(player.error)
