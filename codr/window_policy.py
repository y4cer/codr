"""Make the companion an ICCCM No Input window, not a Globally Active one.

GTK's accept_focus=False sets WM_HINTS.input=False but leaves WM_TAKE_FOCUS
advertised. Those two values together still describe a focus-capable window.
Only the decorative main window uses this policy; explicit dialogs keep focus.
"""

import ctypes as C
from .xinput import library


def remove_take_focus(display_name, window_id):
    D, U, I, P = C.c_void_p, C.c_ulong, C.c_int, C.POINTER
    x = library("X11", [
        ("XOpenDisplay", D, [C.c_char_p]), ("XCloseDisplay", I, [D]),
        ("XInternAtom", U, [D, C.c_char_p, I]),
        ("XGetWMProtocols", I, [D, U, P(P(U)), P(I)]),
        ("XSetWMProtocols", I, [D, U, P(U), I]),
        ("XSync", I, [D, I]), ("XFree", I, [D]),
    ])
    display = x.XOpenDisplay(display_name.encode())
    if not display:
        raise RuntimeError("Cannot apply the X11 window focus policy")
    protocols, count = P(U)(), I()
    try:
        if not x.XGetWMProtocols(display, window_id, C.byref(protocols), C.byref(count)):
            return False
        take_focus = x.XInternAtom(display, b"WM_TAKE_FOCUS", 0)
        keep = [protocols[i] for i in range(count.value) if protocols[i] != take_focus]
        if len(keep) == count.value:
            return False
        atoms = (U * len(keep))(*keep)
        if not x.XSetWMProtocols(display, window_id, atoms, len(keep)):
            raise RuntimeError("Cannot remove WM_TAKE_FOCUS from the companion")
        x.XSync(display, 0)
        return True
    finally:
        if protocols:
            x.XFree(protocols)
        x.XCloseDisplay(display)
