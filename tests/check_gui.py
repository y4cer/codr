"""Exercise real GTK clicks on the disposable X server used by check_x11.py."""

import ctypes as C
import os
from pathlib import Path
import sys
import tempfile

display = os.environ.get("LITTLE_CODER_TEST_DISPLAY")
if not display:
    raise SystemExit("Set LITTLE_CODER_TEST_DISPLAY to a disposable X server.")
os.environ["DISPLAY"] = display
os.environ["XDG_SESSION_TYPE"] = "x11"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codr.app import Companion, Gtk, Gdk, GLib
from codr.art import ui_scale, window_size
from codr.model import Game, State
from codr.xinput import X11Source, library

x = library("X11", [("XOpenDisplay", C.c_void_p, [C.c_char_p]),
                     ("XSync", C.c_int, [C.c_void_p, C.c_int]),
                     ("XCloseDisplay", C.c_int, [C.c_void_p])])
xtst = library("Xtst", [("XTestFakeMotionEvent", C.c_int,
                        [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_ulong]),
                       ("XTestFakeButtonEvent", C.c_int,
                        [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]),
                       ("XTestFakeKeyEvent", C.c_int,
                        [C.c_void_p, C.c_uint, C.c_int, C.c_ulong])])
connection = x.XOpenDisplay(None)
errors = []

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "state.json"
    game = Game(State(coins=100, shipped=3, unlocked=3))
    source = X11Source().start()
    app = Companion(game, source, path)
    # Input must wake GTK even when the animation/polling timer is disabled.
    GLib.source_remove(app.animation_timer)
    app.animation_timer = None

    def click(name):
        bx, by, bw, bh = app.renderer.buttons[name]
        _, ox, oy = app.area.get_window().get_origin()
        scale = ui_scale(app.compact, app.scale_override)
        xtst.XTestFakeMotionEvent(connection, -1, int(ox + (bx + bw / 2) * scale), int(oy + (by + bh / 2) * scale), 0)
        xtst.XTestFakeButtonEvent(connection, 1, 1, 0)
        xtst.XTestFakeButtonEvent(connection, 1, 0, 0)
        x.XSync(connection, 0)

    def screenshot():
        win = app.window.get_window()
        pixbuf = Gdk.pixbuf_get_from_window(win, 0, 0, *window_size(app.compact))
        pixbuf.savev("/tmp/little-coder-gui" + ("-compact" if app.compact else "") + ".png", "png", [], [])

    def type_key():
        xtst.XTestFakeKeyEvent(connection, 38, 1, 0)
        xtst.XTestFakeKeyEvent(connection, 38, 0, 0)
        x.XSync(connection, 0)

    steps_list = [
        lambda: click("upgrade"),
        lambda: assert_equal((game.state.tools, game.state.coins), (1, 60)),
        lambda: click("project"),
        lambda: assert_equal(len(app.goals.buttons), 24),
        lambda: assert_equal(app.goals.buttons[23].get_sensitive(), False),
        lambda: app.goals.buttons[1].clicked(),
        lambda: assert_equal(game.state.project, 1),
        lambda: click("theme"),
        lambda: assert_equal(game.state.theme, 1),
        lambda: click("pause"),
        lambda: assert_equal(game.paused, True),
        lambda: click("pause"),
        lambda: assert_equal(game.paused, False),
        type_key,
        lambda: assert_equal(game.state.progress, 2),
        lambda: assert_equal(game.long_progress, 1),
        screenshot,
        lambda: click("long_goals"),
        lambda: assert_equal(len(app.goals.long_buttons), 8),
        lambda: assert_equal(app.goals.notebook.get_current_page(), 1),
        lambda: app.goals.long_buttons[6].clicked(),
        lambda: assert_equal(game.state.long_goal, 6),
        lambda: click("compact"),
        lambda: assert_equal(tuple(app.window.get_size()), (300, 280)),
        lambda: assert_equal(game.state.long_view, 1),
        screenshot,
        type_key,
        lambda: assert_equal(game.state.progress, 4),
        lambda: assert_equal(game.long_progress, 1),
        lambda: assert_equal(game.state.long_progress[0], 1),
        lambda: click("view"),
        lambda: assert_equal(game.state.long_view, 0),
        lambda: click("view"),
        lambda: assert_equal(game.state.long_view, 1),
        lambda: click("compact"),
        lambda: assert_equal(tuple(app.window.get_size()), (336, 512)),
        lambda: (app.persist(), assert_equal(State.load(path), game.state)),
        # A save corrupted after launch must not break Quit or helper cleanup.
        lambda: path.write_text('{broken'),
        lambda: app.persist(),
        lambda: assert_equal(app.save_error.startswith('Cannot save:'), True),
        lambda: click("quit"),
    ]
    steps = iter(steps_list)

    def assert_equal(actual, expected):
        assert actual == expected, (actual, expected)

    executed = 0

    def step():
        global executed
        try:
            next(steps)()
            executed += 1
        except StopIteration:
            app.close()
            return False
        except Exception as exc:
            errors.append(exc)
            app.close()
            return False
        return True

    GLib.timeout_add(250, step)
    GLib.timeout_add_seconds(15, app.close)
    Gtk.main()
    assert app.closed
    assert source.process is None
    assert path.read_text() == '{broken', "Corrupt save was overwritten during close"
    source.close()
    x.XCloseDisplay(connection)

if errors:
    raise errors[0]
assert executed == len(steps_list), f"GUI check ended early: {executed} steps"
print("PASS: native GTK clicks, small/long goals, parallel progress, compact switching, immediate input without timer, saves, quit")
print("Screenshot: /tmp/little-coder-gui.png")
