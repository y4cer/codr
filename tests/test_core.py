import ctypes as C
import json
import os
from pathlib import Path
import socket
import tempfile
import time
import unittest

from little_coder.model import Game, State
from little_coder.ipc import ActivityServer
from little_coder.xinput import physical_press, RAW_KEY_PRESS, KEY_REPEAT


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class GameTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.game = Game(clock=self.clock)

    def activity(self, keys=1):
        self.game.receive({"v": 1, "keys": keys, "saves": 0})

    def test_idle_heartbeat_has_no_rewards(self):
        for _ in range(100):
            self.clock.advance(1)
            self.game.tick()
            self.activity(0)
        self.assertTrue(self.game.connected)
        self.assertEqual(self.game.state.progress, 0)

    def test_single_key_advances_immediately_without_a_timer(self):
        self.activity()
        self.assertEqual(self.game.state.progress, 1)
        self.assertEqual(self.game.state.keys, 1)
        for _ in range(10):
            self.clock.advance(1)
            self.game.tick()
        self.assertEqual(self.game.state.progress, 1)
        self.assertFalse(self.game.active)

    def test_batch_can_complete_multiple_goals_without_losing_work(self):
        self.activity(1000)
        self.assertEqual(self.game.state.progress, 400)
        self.assertEqual(self.game.state.project, 2)
        self.assertEqual(self.game.state.shipped, 2)
        self.assertEqual(self.game.state.coins, 60)
        self.assertEqual(self.game.state.completed, 3)
        self.assertEqual(self.game.state.unlocked, 2)

    def test_pause_resume_drops_stale_activity(self):
        self.activity()
        self.game.toggle_pause()
        self.clock.advance(1)
        self.activity(100)
        self.game.tick()
        self.game.toggle_pause()
        self.clock.advance(1)
        self.game.tick()
        self.assertEqual(self.game.state.progress, 1)
        self.assertEqual(self.game.state.keys, 1)
        self.activity()
        self.assertEqual(self.game.state.progress, 2)

    def test_suspend_and_save_events_do_not_award_work(self):
        self.activity()
        self.clock.advance(3600)
        self.game.tick()
        self.game.receive({"v": 1, "keys": 0, "saves": 1})
        self.assertEqual(self.game.state.progress, 1)
        self.assertEqual(self.game.state.saves, 1)

    def test_queue_and_ship_preserve_current_work(self):
        self.game.state.unlocked = 2
        self.game.state.progress = 239
        self.assertTrue(self.game.queue_project(2))
        self.assertEqual(self.game.state.project, 0)
        self.assertEqual(self.game.state.progress, 239)
        self.activity(2)
        self.assertEqual(self.game.state.project, 2)
        self.assertEqual(self.game.state.queued_project, -1)
        self.assertEqual(self.game.state.coins, 25)
        self.assertEqual(self.game.state.progress, 1)

    def test_locked_goals_cannot_be_queued(self):
        self.assertFalse(self.game.queue_project(23))
        self.assertEqual(self.game.state.queued_project, -1)

    def test_stages_change_at_exact_boundaries(self):
        for expected in range(4):
            self.game.state.progress = expected * 60
            self.assertEqual(self.game.stage_index, expected)
            self.assertEqual(self.game.stage, self.game.project.stages[expected])

    def test_tool_upgrades_are_integer_steps(self):
        self.game.state.tools = 3
        self.activity()
        self.assertEqual(self.game.state.progress, 4)

    def test_upgrade_cannot_spend_unearned_coins(self):
        self.game.upgrade()
        self.assertEqual(self.game.state.tools, 0)
        self.game.state.coins = 45
        self.game.upgrade()
        self.assertEqual((self.game.state.tools, self.game.state.coins), (1, 5))
        self.game.upgrade()
        self.assertEqual(self.game.state.tools, 1)

    def test_bad_events_do_not_change_state(self):
        for event in (None, [], {}, {"v": 1, "keys": -1, "saves": 0},
                      {"v": 1, "keys": True, "saves": 0},
                      {"v": 1, "keys": 1001, "saves": 0},
                      {"v": 1, "keys": 1, "saves": 0, "text": "must not be accepted"}):
            self.assertFalse(self.game.receive(event))
        self.assertEqual(self.game.state, State())
        self.assertFalse(self.game.connected)


class SaveTests(unittest.TestCase):
    def test_roundtrip_atomic_permissions_and_queue(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            state = State(coins=33, shipped=3, unlocked=1, queued_project=1, progress=12)
            state.save(path)
            self.assertEqual(State.load(path), state)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(path.parent.glob('.state-*')), [])
            state.coins = 60
            state.save(path)
            self.assertEqual(State.load(path).coins, 60)

    def test_corrupted_save_is_never_silently_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            for content in ('{bad', '{"version":3}', '{"version":1,"coins":-1}',
                            '{"version":1,"progress":NaN}', '{"version":1,"project":50}'):
                path.write_text(content)
                with self.assertRaises(ValueError):
                    State.load(path)
                self.assertEqual(path.read_text(), content)

    def test_v1_migration_preserves_fraction_and_makes_exact_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            for old, new, target in ((0, 0, 120), (1, 12, 360), (2, 7, 720)):
                original = json.dumps({"version": 1, "project": old, "queued_project": old,
                                       "progress": target / 2, "coins": 87, "tools": 2,
                                       "shipped": 5, "keys": 1234})
                path.write_text(original)
                state = State.load(path)
                self.assertEqual(state.project, new)
                self.assertEqual(state.progress, Game(state).project.target // 2)
                self.assertEqual((state.coins, state.tools, state.keys), (87, 2, 1234))
                self.assertEqual(state.version, 2)
                self.assertEqual(state.queued_project, -1)
                state.save(path)
                self.assertEqual(State.load(path), state)
                backup = path.with_name(path.name + '.v1.bak')
                self.assertEqual(backup.read_text(), original)
                state.save(path)
                self.assertEqual(backup.read_text(), original)
                backup.unlink()

    def test_all_goals_are_reachable_in_the_automatic_journey(self):
        from little_coder.goals import PROJECTS
        game = Game()
        self.assertEqual(len(PROJECTS), 24)
        self.assertEqual(len({p.title for p in PROJECTS}), 24)
        for i, project in enumerate(PROJECTS):
            self.assertEqual(game.state.project, i)
            self.assertEqual(len(project.stages), 4)
            remaining = project.target
            while remaining:
                count = min(remaining, 1000)
                game.receive({"v": 1, "keys": count, "saves": 0})
                remaining -= count
        self.assertEqual(game.unique_completed, 24)
        self.assertEqual(game.state.shipped, 24)
        self.assertEqual(game.state.progress, 0)
        self.assertEqual(game.state.coins, sum(p.reward for p in PROJECTS))


class InputTests(unittest.TestCase):
    def test_repeat_flags_do_not_count_as_new_presses(self):
        self.assertTrue(physical_press(RAW_KEY_PRESS, 0))
        self.assertFalse(physical_press(RAW_KEY_PRESS, KEY_REPEAT))
        self.assertFalse(physical_press(RAW_KEY_PRESS, KEY_REPEAT | 1))
        self.assertFalse(physical_press(14, 0))
        self.assertFalse(physical_press(15, 0))
        self.assertTrue(physical_press(RAW_KEY_PRESS, 0))


class LongGoalTests(unittest.TestCase):
    def test_parallel_progress_uses_real_keys_not_tool_multipliers(self):
        game = Game(State(tools=10))
        game.receive({"v": 1, "keys": 5, "saves": 0})
        self.assertEqual(game.state.progress, 55)
        self.assertEqual(game.long_progress, 5)
        game.clock = lambda: 10**8
        game.tick()
        self.assertEqual(game.long_progress, 5)

    def test_switching_goals_and_reloading_preserves_each_progress(self):
        game = Game()
        game.receive({"v": 1, "keys": 12, "saves": 0})
        self.assertTrue(game.select_long_goal(6))
        game.receive({"v": 1, "keys": 7, "saves": 0})
        self.assertEqual(game.long_progress, 7)
        game.select_long_goal(0)
        self.assertEqual(game.long_progress, 12)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            game.state.save(path)
            restored = Game(State.load(path))
            self.assertEqual(restored.state.long_progress, [12, 0, 0, 0, 0, 0, 7, 0])

    def test_completion_caps_at_target_and_pause_adds_nothing(self):
        game = Game()
        game.state.long_progress[0] = game.long_goal.target - 2
        game.receive({"v": 1, "keys": 5, "saves": 0})
        self.assertEqual(game.long_progress, game.long_goal.target)
        self.assertIn("Completed", game.long_stage)
        self.assertIn("Finished", game.notice)
        game.select_long_goal(1)
        game.toggle_pause()
        game.receive({"v": 1, "keys": 5, "saves": 0})
        self.assertEqual(game.long_progress, 0)

    def test_long_goals_have_meaningful_scale_and_milestones(self):
        from little_coder.goals import LONG_GOALS
        self.assertEqual(len(LONG_GOALS), 8)
        for goal in LONG_GOALS:
            self.assertGreaterEqual(goal.target, 500_000)
            self.assertGreaterEqual(len(goal.stages), 12)
            self.assertEqual(len(goal.stages), len(set(goal.stages)))

    def test_old_v2_save_gets_zeroed_long_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            path.write_text('{"version":2,"keys":1000,"progress":100}')
            state = State.load(path)
            self.assertEqual(state.progress, 100)
            self.assertEqual(state.long_progress, [0] * 8)
            for broken in ([], [0] * 7, [-1] + [0] * 7, [True] + [0] * 7):
                path.write_text(json.dumps({"version": 2, "long_progress": broken}))
                with self.assertRaises(ValueError):
                    State.load(path)


class SocketTests(unittest.TestCase):
    def test_fragmentation_invalid_data_multiple_clients_and_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "activity.sock"
            with ActivityServer(path) as server:
                with self.assertRaises(RuntimeError):
                    ActivityServer(path).start()
                with socket.socket(socket.AF_UNIX) as one, socket.socket(socket.AF_UNIX) as two:
                    one.connect(str(path))
                    two.connect(str(path))
                    one.sendall(b'{"v":1,"keys":')
                    two.sendall(b'bad json\n{"v":1,"keys":2,"saves":0}\n')
                    one.sendall(b'3,"saves":1}\n')
                    deadline = time.monotonic() + 2
                    while server.events.qsize() < 2 and time.monotonic() < deadline:
                        time.sleep(0.01)
                    game = Game()
                    server.drain(game)
                    self.assertEqual((game.state.keys, game.state.saves), (5, 1))
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(path.exists())
            with ActivityServer(path):
                self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
