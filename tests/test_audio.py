"""Audio continuity, old saves and worker failure/restart without audible output."""

from array import array
import math
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch


from codr.audio import AudioPlayer
from codr.model import State
from codr.synthesis import Envelope, GAINS, RATE, RainEnvelope, SoundGraph, drop_kernel, noise_kernel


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
    def test_filter_energy_and_noise_spectrum(self):
        for args in ((1, 60, 850), (2, 45, 1800), (.6, 250, 4600), (1.6, 70, 1100)):
            kernel = noise_kernel(*args)
            self.assertTrue(all(math.isfinite(x) for x in kernel))
            self.assertAlmostEqual(sum(x*x for x in kernel), 1, places=10)
            power, low, high = args
            measured, expected = [], []
            for frequency in (100, 300, 1000, 4000):
                angle = math.tau * frequency / RATE
                response = sum(x * complex(math.cos(angle*i), -math.sin(angle*i)) for i, x in enumerate(kernel))
                measured.append(abs(response))
                expected.append(max(frequency, low)**(-power/2) * frequency / math.hypot(frequency, low)
                                / math.sqrt(1 + (frequency/high)**4))
            for actual, wanted in zip(measured, expected):
                difference = 20 * math.log10((actual / measured[1]) / (wanted / expected[1]))
                self.assertLess(abs(difference), .6)
        self.assertAlmostEqual(sum(x*x for x in drop_kernel()), 1, places=10)

    def test_rapid_ramp_reversals_are_continuous(self):
        import gi
        gi.require_version('Gst', '1.0')
        gi.require_version('GstController', '1.0')
        from gi.repository import Gst, GstController
        Gst.init(None)
        element = Gst.ElementFactory.make('volume')
        ramp = Envelope(element, GstController)
        ramp.ramp(0, .7, Gst.SECOND)
        midway = ramp.value(Gst.SECOND // 2)
        ramp.ramp(Gst.SECOND // 2, 0, Gst.SECOND)
        self.assertAlmostEqual(midway, .35)
        self.assertAlmostEqual(ramp.value(Gst.SECOND // 2), midway)
        self.assertEqual(ramp.value(2 * Gst.SECOND), 0)
        self.assertEqual(ramp.source.get_count(), 3)
        element.sync_values(Gst.SECOND // 4)
        self.assertAlmostEqual(element.get_property('volume'), .175)
        ramp.ramp(Gst.SECOND, 0, Gst.SECOND // 10)
        self.assertEqual(ramp.end, Gst.SECOND + Gst.SECOND // 10)

    def test_rain_timeline_stays_bounded(self):
        control = MagicMock()
        rain = RainEnvelope(control, seed=18)
        # The filter delivers large buffers with boundaries between 2 ms points.
        duration = 256_020_833
        for i in range(40):
            start = i * duration
            rain.extend(start, start + duration)
            self.assertLessEqual(rain.points[0], start)
            self.assertGreaterEqual(rain.points[-1], start + duration)
            self.assertLess(len(rain.points), 132)
            self.assertLess(len(rain.drops), 40)
        self.assertTrue(control.unset.called)
        start = 3600 * 1_000_000_000
        rain.extend(start, start + duration)
        self.assertLess(len(rain.points), 132)
        for call in control.set.call_args_list:
            self.assertTrue(math.isfinite(call.args[1]))
            self.assertGreaterEqual(call.args[1], 0)

    def test_native_ramp_preserves_buffered_history(self):
        import gi
        gi.require_version('Gst', '1.0')
        gi.require_version('GstController', '1.0')
        from gi.repository import Gst, GstController
        Gst.init(None)
        pipeline = Gst.parse_launch(
            'audiotestsrc wave=square freq=0 volume=1 num-buffers=70 samplesperbuffer=480 '
            '! audio/x-raw,format=F32LE,channels=1,rate=48000 '
            '! volume name=gain volume=0 ! fakesink name=sink sync=false signal-handoffs=true')
        ramp = Envelope(pipeline.get_by_name('gain'), GstController)
        ramp.ramp(0, 1, 1500 * Gst.MSECOND)
        ramp.ramp(600 * Gst.MSECOND, .5, 50 * Gst.MSECOND)
        gains = []

        def capture(_sink, buffer, _pad):
            sample = array('f', buffer.extract_dup(0, 4))
            if sys.byteorder != 'little':
                sample.byteswap()
            gains.append(sample[0])

        pipeline.get_by_name('sink').connect('handoff', capture)
        try:
            pipeline.set_state(Gst.State.PLAYING)
            message = pipeline.get_bus().timed_pop_filtered(
                3 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            self.assertIsNotNone(message)
            self.assertEqual(message.type, Gst.MessageType.EOS)
            self.assertEqual(len(gains), 70)
            self.assertAlmostEqual(gains[30], .2, places=5)
            self.assertLess(max(abs(b-a) for a, b in zip(gains, gains[1:])), .021)
        finally:
            pipeline.set_state(Gst.State.NULL)

    def test_native_presets_are_finite_and_tone_level_is_preserved(self):
        # Real native graph into appsink: no audio device and no extra libraries.
        import gi
        gi.require_version('Gst', '1.0')
        gi.require_version('GstController', '1.0')
        from gi.repository import Gst, GstController
        Gst.init(None)
        for preset in range(3):
            sink = Gst.ElementFactory.make('appsink')
            sink.set_property('sync', True)
            sink.set_property('max-buffers', 8)
            graph = SoundGraph(Gst, GstController, sink)
            samples = array('f')
            graph.update(preset, 50, True)
            try:
                # The sink must have samples before PLAYING to supply its clock.
                graph.pipeline.set_state(Gst.State.PAUSED)
                self.assertIsNotNone(sink.emit('try-pull-preroll', 2 * Gst.SECOND))
                graph.pipeline.set_state(Gst.State.PLAYING)
                deadline = time.monotonic() + 8
                while len(samples) < 3 * RATE * 2 and time.monotonic() < deadline:
                    graph.update(preset, 50, True)
                    sample = sink.emit('try-pull-sample', Gst.SECOND // 10)
                    if sample:
                        buf = sample.get_buffer()
                        block = array('f')
                        block.frombytes(buf.extract_dup(0, buf.get_size()))
                        if sys.byteorder != 'little':
                            block.byteswap()
                        samples.extend(block)
                    message = graph.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
                    self.assertIsNone(message, message.parse_error() if message else None)
                self.assertGreaterEqual(len(samples), 3 * RATE * 2)
                if preset == 0:
                    # The outgoing preset already has samples buffered for the mix.
                    fade = graph.pipeline.get_by_name('fade0')
                    valid, rendered = fade.query_position(Gst.Format.TIME)
                    self.assertTrue(valid)
                    graph.update(1, 75, True)
                    self.assertGreaterEqual(graph.fades[0].start, rendered)
                    self.assertEqual(graph.fades[0].start, graph.fades[1].start)
                    self.assertEqual(graph.master.start, graph.fades[0].start)
            finally:
                graph.close()
            self.assertTrue(all(math.isfinite(x) for x in samples))
            self.assertLess(max(map(abs, samples)), .5)
            for i in range(2 * RATE * 2, 3 * RATE * 2, 480):
                self.assertGreater(max(map(abs, samples[i:i+480])), 1e-5)
            if preset == 0:
                expected = .7 * 10**(7/20) * GAINS[0] * .5
                for channel, frequency in enumerate((215, 225)):
                    tail = samples[2 * RATE * 2 + channel:3 * RATE * 2:2]
                    real = sum(x * math.cos(math.tau * frequency * i / RATE) for i, x in enumerate(tail))
                    imag = sum(x * math.sin(math.tau * frequency * i / RATE) for i, x in enumerate(tail))
                    self.assertAlmostEqual(2 * math.hypot(real, imag) / len(tail), expected, delta=.002)


class PlaybackTests(unittest.TestCase):
    def wait_for(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_stalled_clock_stops_and_closes(self):
        import gi
        gi.require_version('Gst', '1.0')
        from gi.repository import Gst
        Gst.init(None)
        started = threading.Event()
        graph = MagicMock()
        graph.pipeline.get_bus.return_value.pop_filtered.return_value = None
        graph.pipeline.get_state.return_value = (None, Gst.State.PLAYING, None)
        graph.update.return_value = False
        def start(_state):
            started.set()
            return Gst.StateChangeReturn.SUCCESS
        graph.pipeline.set_state.side_effect = start
        with patch('codr.synthesis.SoundGraph', return_value=graph):
            player = AudioPlayer(lambda: None, sink='fakesink')
            try:
                player.configure(enabled=True)
                self.assertTrue(started.wait(3))
                player.configure(enabled=False)
                self.wait_for(lambda: player.status == 'Off', timeout=3)
                self.assertEqual(graph.close.call_count, 1)
                started.clear()
                player.configure(enabled=True)
                self.assertTrue(started.wait(3))
                player.close()
                self.assertFalse(player._thread.is_alive())
                self.assertEqual(graph.close.call_count, 2)
                self.assertIsNone(player.error)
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
