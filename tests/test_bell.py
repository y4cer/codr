"""Timer completion and finite bell playback, without using an audio device."""

from array import array
import contextlib
import io
import math
import sys
import time
import unittest
from unittest.mock import Mock, patch

from codr.app import Companion
from codr.bell import DURATION, RATE, TimerBell, bell_pcm
from codr.model import Game, State


class TimerCompletionTests(unittest.TestCase):
    def make_app(self):
        now = [0]
        app = Companion.__new__(Companion)
        app.game = Game(clock=lambda: now[0])
        app.demo = False
        app.bell = Mock()
        app.persist = Mock()
        app.changed = Mock()
        return app, now

    @patch('codr.app.send_notification')
    def test_each_finished_phase_rings_once_without_desktop_notifications(self, notify):
        for phase in ('focus', 'short', 'long'):
            with self.subTest(phase=phase):
                app, now = self.make_app()
                timer = app.game.pomodoro
                timer.configure(notifications=False)
                timer.begin_phase(phase, running=True)
                now[0] += timer.state.duration
                app.advance_pomodoro()
                app.advance_pomodoro()
                app.bell.ring.assert_called_once_with()
        notify.assert_not_called()

    @patch('codr.app.send_notification')
    def test_bell_setting_is_independent_and_demo_stays_silent(self, notify):
        app, _ = self.make_app()
        app.game.pomodoro.configure(bell=False)
        app.notify_pomodoro('focus')
        app.bell.ring.assert_not_called()
        notify.assert_called_once()
        notify.reset_mock()
        app.demo = True
        app.game.pomodoro.configure(bell=True)
        app.notify_pomodoro('short')
        app.bell.ring.assert_not_called()
        notify.assert_not_called()

    @patch('codr.app.send_notification')
    def test_early_pause_skip_and_reset_do_not_ring(self, _notify):
        app, now = self.make_app()
        app.game.pomodoro.begin_phase('short', running=True)
        now[0] = 5
        for action in ('pomo_toggle', 'pomo_skip', 'pomo_reset'):
            app.action(action)
        app.bell.ring.assert_not_called()

    def test_old_saves_enable_bell_and_preference_roundtrips(self):
        self.assertTrue(State.from_dict({'version': 2}).pomodoro.bell)
        state = State.from_dict({'version': 2, 'pomodoro': {'bell': False}})
        self.assertFalse(state.pomodoro.bell)
        with self.assertRaises(ValueError):
            State.from_dict({'version': 2, 'pomodoro': {'bell': 1}})


class BellPlaybackTests(unittest.TestCase):
    def test_strike_has_silent_edges_and_headroom(self):
        samples = array('f')
        samples.frombytes(bell_pcm())
        if sys.byteorder != 'little':
            samples.byteswap()
        self.assertEqual(len(samples), round(RATE * DURATION))
        self.assertEqual(samples[0], 0)
        self.assertEqual(samples[-1], 0)
        self.assertTrue(all(math.isfinite(v) for v in samples))
        self.assertLess(max(map(abs, samples)), .225)
        self.assertGreater(max(map(abs, samples)), .1)
        self.assertLess(sum(v*v for v in samples[-RATE//4:]),
                        sum(v*v for v in samples[:RATE//4:]) / 100)

    def test_finite_playback_repeated_requests_and_close(self):
        bell = TimerBell(sink='fakesink')
        self.addCleanup(bell.close)
        self.assertIsNone(bell._thread)
        start = time.monotonic()
        bell.ring()
        first = bell._thread
        bell.ring()
        self.assertIs(bell._thread, first)
        first.join(timeout=4)
        self.assertFalse(first.is_alive())
        self.assertIsNone(bell.error)
        self.assertGreaterEqual(time.monotonic() - start, DURATION - .1)
        bell.ring()
        self.assertIsNot(bell._thread, first)
        bell.close()
        self.assertFalse(bell._thread.is_alive())
        last = bell._thread
        bell.ring()
        self.assertIs(bell._thread, last)

    def test_output_failure_can_retry(self):
        bell = TimerBell(sink='codr-no-such-sink')
        self.addCleanup(bell.close)
        with contextlib.redirect_stderr(io.StringIO()):
            bell.ring()
            bell._thread.join(timeout=4)
        self.assertIsNotNone(bell.error)
        bell.sink = 'fakesink'
        bell.ring()
        bell._thread.join(timeout=4)
        self.assertFalse(bell._thread.is_alive())
        self.assertIsNone(bell.error)
