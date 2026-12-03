"""Regressions for startup event delivery and recoverable GUI failures."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cairo

from codr.app import Companion
from codr.art import Renderer
from codr.model import Game, State
from codr.xinput import X11Source


class CaptureStartupTests(unittest.TestCase):
    def test_ready_and_first_keys_in_one_read_are_not_dropped(self):
        source = X11Source()
        process = Mock()
        process.poll.return_value = None
        with patch('codr.xinput.subprocess.Popen', return_value=process), \
             patch('codr.xinput.os.set_blocking'), \
             patch.object(source, '_read', side_effect=[
                 [{'ready': True}, {'v': 1, 'keys': 7}], []]):
            source.start()
            game = Game()
            source.drain(game)
            self.assertEqual(game.state.keys, 7)
            self.assertEqual(source.pending, [])
            source.close()

    def test_failed_setup_or_handshake_reaps_helper(self):
        for stage in ('setup', 'handshake'):
            with self.subTest(stage=stage):
                source = X11Source()
                process = Mock()
                process.poll.return_value = None
                with patch('codr.xinput.subprocess.Popen', return_value=process), \
                     patch('codr.xinput.os.set_blocking', side_effect=OSError('setup') if stage == 'setup' else None), \
                     patch.object(source, '_read', side_effect=ValueError('bad handshake')):
                    with self.assertRaises((OSError, ValueError)):
                        source.start()
                process.terminate.assert_called_once()
                process.wait.assert_called_once()
                process.stdout.close.assert_called_once()
                process.stderr.close.assert_called_once()
                self.assertIsNone(source.process)


class PersistenceBoundaryTests(unittest.TestCase):
    def test_external_corruption_is_preserved_and_gui_can_recover(self):
        for bad in ('{bad', '[]', '{"version":2,"coins":-1}'):
            with self.subTest(content=bad), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'state.json'
                State().save(path)
                game = Game(State.load(path))
                path.write_text(bad)
                app = Companion.__new__(Companion)
                app.game, app.save_path = game, path
                app.input_error, app.save_error = 'Keyboard connection lost', None
                with patch('builtins.print'):
                    app.persist()
                self.assertIn('Cannot save:', app.error)
                self.assertGreater(app.last_save, 0)
                self.assertEqual(path.read_text(), bad)
                self.assertEqual(list(path.parent.glob('.state-*')), [])
                path.write_text('{"version":2}')
                app.persist()
                self.assertIsNone(app.save_error)
                self.assertEqual(app.error, 'Keyboard connection lost')
                self.assertEqual(State.load(path), game.state)

    def test_compact_error_is_visible_without_a_terminal(self):
        game = Game(clock=lambda: 0)
        renderer = Renderer()
        frames = []
        for error in (None, 'Cannot save: permission denied'):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 420, 392)
            renderer.draw(cairo.Context(surface), game, 0, compact=True, error=error)
            frames.append(bytes(surface.get_data()))
        self.assertNotEqual(*frames)

    def test_pause_at_deadline_preserves_user_intent_in_controller(self):
        now = [0]
        game = Game(clock=lambda: now[0])
        game.pomodoro.configure(auto_break=False)
        game.pomodoro.toggle()
        now[0] = 1500
        app = Companion.__new__(Companion)
        app.game = game
        app.changed = Mock()
        app.notify_pomodoro = Mock()
        app.action('pomo_toggle')
        self.assertEqual(game.pomodoro.state.phase, 'short')
        self.assertFalse(game.pomodoro.running)
        app.notify_pomodoro.assert_called_once_with('focus')
