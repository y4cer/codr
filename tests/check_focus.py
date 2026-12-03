"""Check focus hints and an actual Alt+Shift layout switch in disposable X11."""

import ctypes as C
import os
from pathlib import Path
import subprocess
import sys

display = os.environ.get("LITTLE_CODER_TEST_DISPLAY")
if not display:
    raise SystemExit("Set LITTLE_CODER_TEST_DISPLAY to a disposable X server")
os.environ["DISPLAY"] = display
os.environ["XDG_SESSION_TYPE"] = "x11"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from little_coder.app import Companion, Gtk, GLib
from little_coder.model import Game
from little_coder.xinput import X11Source, library
import gi
gi.require_version("GdkX11", "3.0")
from gi.repository import GdkX11

D, U, I, P = C.c_void_p, C.c_ulong, C.c_int, C.POINTER


class WMHints(C.Structure):
    _fields_ = [("flags", C.c_long), ("input", I)]


x = library("X11", [
    ("XOpenDisplay", D, [C.c_char_p]), ("XCloseDisplay", I, [D]),
    ("XDefaultRootWindow", U, [D]), ("XSync", I, [D, I]),
    ("XCreateSimpleWindow", U, [D, U, I, I, C.c_uint, C.c_uint, C.c_uint, U, U]),
    ("XMapWindow", I, [D, U]), ("XDestroyWindow", I, [D, U]),
    ("XSetInputFocus", I, [D, U, I, U]), ("XGetInputFocus", I, [D, P(U), P(I)]),
    ("XGetWMHints", P(WMHints), [D, U]), ("XFree", I, [D]),
    ("XkbGetState", I, [D, C.c_uint, D]),
    ("XInternAtom", U, [D, C.c_char_p, I]),
    ("XGetWMProtocols", I, [D, U, P(P(U)), P(I)]),
])
xtst = library("Xtst", [("XTestFakeKeyEvent", I, [D, C.c_uint, I, U])])
connection = x.XOpenDisplay(None)
assert connection
editor = x.XCreateSimpleWindow(connection, x.XDefaultRootWindow(connection), 0, 0, 200, 100, 0, 0, 0)
x.XMapWindow(connection, editor)
x.XSync(connection, 0)
subprocess.run(["setxkbmap", "-display", display, "-layout", "us,ru", "-option", "grp:alt_shift_toggle"], check=True)
app = Companion(Game(), X11Source().start(), None)
errors, groups = [], []


def layout_group():
    state = (C.c_ubyte * 128)()
    assert x.XkbGetState(connection, 0x100, state) == 0
    return state[0]


def focus_editor():
    x.XSetInputFocus(connection, editor, 2, 0)
    x.XSync(connection, 0)
    groups.append(layout_group())
    for code, down in ((64, 1), (50, 1), (50, 0), (64, 0)):
        xtst.XTestFakeKeyEvent(connection, code, down, 0)
    x.XSync(connection, 0)
    return False


def verify():
    try:
        focus, revert = U(), I()
        x.XGetInputFocus(connection, C.byref(focus), C.byref(revert))
        assert focus.value == editor, "Companion stole keyboard focus"
        groups.append(layout_group())
        assert groups[0] != groups[1], f"Alt+Shift did not actually change layout: {groups}"
        xid = GdkX11.X11Window.get_xid(app.window.get_window())
        hints = x.XGetWMHints(connection, xid)
        assert hints
        try:
            assert hints.contents.flags & 1 and not hints.contents.input
        finally:
            x.XFree(hints)
        assert not app.window.get_accept_focus()
        assert app.window.get_skip_taskbar_hint()
        assert app.game.state.keys == 2
        assert_no_input_protocol()
        # GTK must not reintroduce focus on resize or remap.
        app.action("compact")
        app.window.hide()
        app.window.show_all()
        app.window.get_display().sync()
        assert_no_input_protocol()
        # An explicitly opened catalog remains a normal focusable dialog.
        app.show_goals()
        app.goal_window.get_display().sync()
        assert app.goal_window.get_accept_focus()
    except Exception as exc:
        errors.append(exc)
    finally:
        app.close()
    return False


def assert_no_input_protocol():
    xid = GdkX11.X11Window.get_xid(app.window.get_window())
    protocols, count = P(U)(), I()
    assert x.XGetWMProtocols(connection, xid, C.byref(protocols), C.byref(count))
    try:
        atoms = {protocols[i] for i in range(count.value)}
        assert x.XInternAtom(connection, b"WM_TAKE_FOCUS", 0) not in atoms, "GTK still advertises focus capability"
        assert x.XInternAtom(connection, b"WM_DELETE_WINDOW", 0) in atoms, "Close protocol must be preserved"
    finally:
        x.XFree(protocols)


GLib.timeout_add(200, focus_editor)
GLib.timeout_add(600, verify)
Gtk.main()
x.XDestroyWindow(connection, editor)
x.XCloseDisplay(connection)
if errors:
    raise errors[0]
print(f"PASS: Alt+Shift {groups[0]} -> {groups[1]}, editor kept focus, No Input protocols survive resize/remap; catalog remains focusable")
