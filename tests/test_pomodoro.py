"""Timer boundaries, restart recovery and independence from coding progress."""

from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from codr.model import Game, State
from codr.pomodoro import Pomodoro, PomodoroState


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.day = date(2026, 12, 3)
        self.timer = Pomodoro(clock=lambda: self.now, today=lambda: self.day)

    def advance(self, seconds):
        self.now += seconds
        return self.timer.tick()

    def test_deadline_pause_resume_and_seconds_round_up(self):
        t = self.timer
        t.toggle()
        self.advance(0.1)
        self.assertEqual(t.display_time, '25:00')
        self.advance(1.1)
        self.assertEqual(t.display_time, '24:59')
        t.toggle()
        remaining = t.state.remaining
        self.advance(1000)
        self.assertEqual(t.state.remaining, remaining)
        t.toggle()
        self.assertEqual(self.advance(remaining), 'focus')
        self.assertEqual(t.state.completed, 1)
        self.assertEqual(t.state.phase, 'short')
        self.assertTrue(t.running)
        self.assertIsNone(t.tick())

    def test_pause_on_phase_boundary_never_starts_the_next_interval(self):
        for phase in ('focus', 'short', 'long'):
            for auto_start in (False, True):
                with self.subTest(phase=phase, auto_start=auto_start):
                    timer = Pomodoro(clock=lambda: self.now)
                    timer.configure(auto_focus=auto_start, auto_break=auto_start)
                    timer.begin_phase(phase, running=True)
                    self.now += timer.state.duration
                    self.assertEqual(timer.toggle(), phase)
                    self.assertFalse(timer.running)
                    self.assertEqual(timer.state.remaining, timer.state.duration)

    def test_four_focus_sessions_and_long_break_then_new_cycle(self):
        t = self.timer
        for i in range(4):
            t.toggle()
            self.assertEqual(self.advance(1500), 'focus')
            self.assertEqual(t.state.cycle, i + 1)
            self.assertEqual(t.state.phase, 'long' if i == 3 else 'short')
            self.assertEqual(self.advance(900 if i == 3 else 300), 'long' if i == 3 else 'short')
            self.assertFalse(t.running)
        self.assertEqual(t.state.cycle, 0)
        self.assertEqual(t.state.completed, 4)
        self.assertEqual(t.state.focus_seconds, 6000)
        self.assertEqual(t.state.today_completed, 4)

    def test_delayed_callback_never_generates_multiple_sessions(self):
        t = self.timer
        t.configure(auto_focus=True)
        t.toggle()
        self.advance(10**6)
        self.assertEqual(t.state.completed, 1)
        self.assertEqual(t.state.remaining, 300)
        self.assertTrue(t.running)

    def test_skip_only_break_and_reset_keep_statistics(self):
        t = self.timer
        self.assertFalse(t.skip_break())
        t.configure(interval=1)
        t.toggle()
        self.advance(1500)
        self.assertTrue(t.skip_break())
        self.assertEqual((t.state.phase, t.state.cycle, t.state.completed), ('focus', 0, 1))
        t.toggle()
        self.advance(10)
        t.reset()
        self.assertFalse(t.running)
        self.assertEqual(t.state.remaining, 1500)
        self.assertEqual(t.state.completed, 1)

    def test_config_preserves_current_interval_and_controls_next(self):
        t = self.timer
        t.toggle()
        self.advance(10)
        t.configure(focus_minutes=40, short_minutes=10, auto_break=False, auto_focus=True)
        self.assertEqual(t.state.remaining, 1490)
        self.advance(1490)
        self.assertEqual(t.state.remaining, 600)
        self.assertFalse(t.running)
        t.toggle()
        self.advance(600)
        self.assertEqual(t.state.remaining, 2400)
        self.assertTrue(t.running)
        with self.assertRaises(ValueError):
            t.configure(focus_minutes=0)
        self.assertEqual(t.state.focus_minutes, 40)

    def test_day_rollover_counts_completed_sessions_on_completion_day(self):
        t = self.timer
        t.toggle()
        self.advance(1499)
        self.day = date(2026, 12, 4)
        self.advance(1)
        self.assertEqual(t.state.today, '2026-12-04')
        self.assertEqual(t.state.today_completed, 1)
        self.day = date(2026, 12, 5)
        t.tick()
        self.assertEqual(t.state.today_completed, 0)
        self.assertEqual(t.state.completed, 1)

    def test_save_reload_is_paused_without_offline_time(self):
        game = Game(clock=lambda: self.now)
        game.pomodoro.toggle()
        self.now += 123.5
        game.pomodoro.tick()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            game.state.save(path)
            self.now += 999999
            loaded = Game(State.load(path), clock=lambda: self.now)
            self.assertFalse(loaded.pomodoro.running)
            self.assertEqual(loaded.pomodoro.state.remaining, 1376.5)
            loaded.pomodoro.tick()
            self.assertEqual(loaded.pomodoro.state.completed, 0)
            loaded.pomodoro.toggle()
            self.now += 1376.5
            self.assertEqual(loaded.pomodoro.tick(), 'focus')

    def test_game_pause_and_typing_do_not_control_timer_or_earn_time_rewards(self):
        game = Game(clock=lambda: self.now)
        game.pomodoro.toggle()
        game.toggle_pause()
        self.now += 1500
        game.pomodoro.tick()
        self.assertEqual(game.state.keys, 0)
        self.assertEqual(game.state.progress, 0)
        self.assertEqual(game.state.coins, 0)
        self.assertEqual(game.pomodoro.state.completed, 1)
        game.toggle_pause()
        game.receive({'v': 1, 'keys': 10})
        self.assertEqual(game.state.progress, 10)
        self.assertEqual(game.pomodoro.state.remaining, 300)

    def test_old_saves_and_bad_timer_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            path.write_text('{"version":2,"keys":100,"progress":100}')
            state = State.load(path)
            self.assertEqual(state.pomodoro, PomodoroState())
            for broken in ({'remaining': float('nan')}, {'remaining': -1}, {'remaining': 0},
                           {'phase': 'bad'}, {'auto_break': 1}, {'interval': 0},
                           {'today': 'nonsense'}, {'duration': 0}, {'completed': True}):
                content = dict(asdict(state), pomodoro=broken)
                path.write_text(json.dumps(content))
                with self.assertRaises(ValueError):
                    State.load(path)


if __name__ == '__main__':
    unittest.main()
