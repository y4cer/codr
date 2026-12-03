"""Real server autorepeat check; run only on a disposable X display."""

import ctypes as C
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from little_coder.xinput import Event, X11Source, library
from little_coder.model import Game

display = os.environ.get("LITTLE_CODER_TEST_DISPLAY")
if not display:
    raise SystemExit("Set LITTLE_CODER_TEST_DISPLAY to a disposable X server")
os.environ["DISPLAY"] = display
os.environ["XDG_SESSION_TYPE"] = "x11"
D, U, I = C.c_void_p, C.c_ulong, C.c_int
x = library("X11", [
    ("XOpenDisplay", D, [C.c_char_p]), ("XCloseDisplay", I, [D]),
    ("XDefaultRootWindow", U, [D]), ("XSync", I, [D, I]),
    ("XCreateSimpleWindow", U, [D, U, I, I, C.c_uint, C.c_uint, C.c_uint, U, U]),
    ("XSelectInput", I, [D, U, C.c_long]), ("XMapWindow", I, [D, U]),
    ("XSetInputFocus", I, [D, U, I, U]), ("XDestroyWindow", I, [D, U]),
    ("XPending", I, [D]), ("XNextEvent", I, [D, C.POINTER(Event)]),
    ("XAutoRepeatOn", I, [D]), ("XkbSetAutoRepeatRate", I, [D, C.c_uint, C.c_uint, C.c_uint]),
    ("XGrabKeyboard", I, [D, U, I, I, I, U]), ("XUngrabKeyboard", I, [D, U]),
])
xtst = library("Xtst", [("XTestFakeKeyEvent", I, [D, C.c_uint, I, U])])
connection = x.XOpenDisplay(None)
assert connection
window = x.XCreateSimpleWindow(connection, x.XDefaultRootWindow(connection), 0, 0, 200, 100, 0, 0, 0)
x.XSelectInput(connection, window, 3)  # KeyPressMask | KeyReleaseMask
x.XMapWindow(connection, window)
x.XSetInputFocus(connection, window, 2, 0)
x.XAutoRepeatOn(connection)
assert x.XkbSetAutoRepeatRate(connection, 0x100, 80, 20)
x.XSync(connection, 0)
source = X11Source().start()
game = Game()


def key(code, down):
    xtst.XTestFakeKeyEvent(connection, code, int(down), 0)
    x.XSync(connection, 0)


def pump(seconds):
    presses = 0
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        source.drain(game)
        while x.XPending(connection):
            event = Event()
            x.XNextEvent(connection, C.byref(event))
            presses += event.type == 2
        time.sleep(0.005)
    return presses


try:
    assert x.XGrabKeyboard(connection, window, 0, 1, 1, 0) == 0
    key(38, True)
    repeated = pump(1.0)
    assert repeated >= 5, f"The server did not exercise autorepeat: {repeated}"
    assert game.state.keys == 1, (game.state.keys, repeated)
    key(38, False)
    pump(0.05)
    key(38, True)
    pump(0.03)
    key(38, False)
    pump(0.05)
    assert game.state.keys == 2
    for _ in range(7):
        key(38, True)
        key(38, False)
    pump(0.1)
    assert game.state.keys == 9, "Rapid real taps must not be debounced away"
    key(50, True)  # Shift held while a different key is held/repeated.
    key(38, True)
    pump(0.3)
    key(38, False)
    key(50, False)
    pump(0.1)
    assert game.state.keys == 11
    print(f"PASS: {repeated} generated key presses during a hold count as 1; release/repress, 7 fast taps, chord count correctly even during another client's keyboard grab")
finally:
    key(38, False)
    key(50, False)
    x.XUngrabKeyboard(connection, 0)
    source.close()
    x.XDestroyWindow(connection, window)
    x.XCloseDisplay(connection)
