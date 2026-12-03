"""Integration check on a DISPOSABLE X server only (injects synthetic keys).

LITTLE_CODER_TEST_DISPLAY=:98 python3 tests/check_x11.py
Never aim this at a user's normal desktop: the events go to the focused window.
"""

import ctypes as C
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from little_coder.model import Game
from little_coder.xinput import X11Source, library

display = os.environ.get("LITTLE_CODER_TEST_DISPLAY")
if not display:
    raise SystemExit("Set LITTLE_CODER_TEST_DISPLAY to a disposable X server.")
os.environ["DISPLAY"] = display
os.environ["XDG_SESSION_TYPE"] = "x11"
x = library("X11", [("XOpenDisplay", C.c_void_p, [C.c_char_p]),
                     ("XSync", C.c_int, [C.c_void_p, C.c_int]),
                     ("XCloseDisplay", C.c_int, [C.c_void_p])])
xtst = library("Xtst", [("XTestFakeKeyEvent", C.c_int,
                        [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]),
                       ("XTestFakeButtonEvent", C.c_int,
                        [C.c_void_p, C.c_uint, C.c_int, C.c_ulong])])
connection = x.XOpenDisplay(None)
if not connection:
    raise SystemExit("Cannot open test display")
source = X11Source().start()
try:
    game = Game()
    for _ in range(7):
        xtst.XTestFakeKeyEvent(connection, 38, 1, 0)
        xtst.XTestFakeKeyEvent(connection, 38, 0, 0)
    xtst.XTestFakeButtonEvent(connection, 1, 1, 0)
    xtst.XTestFakeButtonEvent(connection, 1, 0, 0)
    x.XSync(connection, 0)
    sent_at = time.monotonic()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        source.drain(game)
        if game.state.keys == 7:
            break
        time.sleep(0.005)
    assert game.state.keys == 7, f"Expected 7 presses, got {game.state.keys}"
    assert game.connected
    assert game.state.progress == 7
    print(f"Input delivery: {(time.monotonic() - sent_at) * 1000:.1f} ms")
    print("PASS: XInput2 counted 7 key presses; releases and mouse clicks excluded")
finally:
    source.close()
    x.XCloseDisplay(connection)
assert source.process is None
print("PASS: capture process stopped cleanly")
