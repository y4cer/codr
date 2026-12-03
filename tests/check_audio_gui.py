"""Exercise sound controls on a disposable X display, always with fakesink."""

import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

display = os.environ.get("LITTLE_CODER_TEST_DISPLAY")
if not display:
    raise SystemExit("Set LITTLE_CODER_TEST_DISPLAY to a disposable X server")
os.environ["DISPLAY"] = display
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codr.app import Companion, Gtk, Gdk
from codr.art import ui_scale, window_size
from codr.model import Game, State


def wait_for(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("GUI condition timed out")


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "state.json"
    app = Companion(Game(), None, path)
    app.audio.sink = "fakesink"
    try:
        wait_for(lambda: "sound" in app.renderer.buttons)
        assert not app.audio.enabled and app.audio._thread is None
        for compact in (False, True):
            if app.compact != compact:
                app.action("compact")
                wait_for(lambda: tuple(app.window.get_size()) == window_size(compact))
            assert not app.window.get_accept_focus()
            bx, by, bw, bh = app.renderer.buttons["sound"]
            scale = ui_scale(compact)
            app.click(app.area, SimpleNamespace(button=1, x=(bx + bw / 2) * scale,
                                               y=(by + bh / 2) * scale))
            panel = app.sound_settings
            wait_for(lambda: panel.window is not None and panel.window.get_mapped())
            assert panel.window.get_accept_focus()
            panel.presets[2].set_active(True)
            panel.volume.set_value(68)
            assert (app.audio.preset, app.audio.volume) == (2, 68)
            panel.switch.set_active(True)
            wait_for(lambda: app.audio.status == "Playing" or app.audio.error)
            assert app.audio.error is None, app.audio.error
            # GTK keeps accepting unrelated actions while PCM is being produced.
            app.game.receive({"v": 1, "keys": 7})
            assert app.game.state.keys >= 7
            panel.presets[0].set_active(True)
            wait_for(lambda: app.audio.preset == 0)
            win = panel.window.get_window()
            Gdk.pixbuf_get_from_window(win, 0, 0, *panel.window.get_size()).savev(
                "/tmp/codr-sound-panel.png", "png", [], [])
            panel.switch.set_active(False)
            wait_for(lambda: app.audio.status == "Off")
            panel.close()
            assert app.sound_settings.window is None
            saved = State.load(path)
            assert (saved.audio_preset, saved.audio_volume) == (0, 68)
        app.action("sound_toggle")
        wait_for(lambda: app.audio.status == "Playing" or app.audio.error)
        assert app.audio.error is None
    finally:
        app.close()
    assert not app.audio._thread.is_alive()
    reopened = Companion(Game(State.load(path)), None, path, compact=True)
    try:
        assert reopened.audio.volume == 68 and not reopened.audio.enabled
        assert reopened.audio._thread is None
    finally:
        reopened.close()
print("PASS: sound button in both sizes, native controls, live playback, save/reopen silent, clean close")
