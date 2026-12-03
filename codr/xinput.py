"""Global X11 key counter using XI2 raw events and the explicit repeat flag.

Only event type and flags are read. Keycodes/text are not decoded or stored.
The child uses a separate X connection and never selects or grabs keyboard focus.
"""

import ctypes as C
import ctypes.util
import json
import os
import select
import subprocess
import sys
import time

RAW_KEY_PRESS = 13
KEY_REPEAT = 1 << 16


class Cookie(C.Structure):
    _fields_ = [("type", C.c_int), ("serial", C.c_ulong), ("send_event", C.c_int),
                ("display", C.c_void_p), ("extension", C.c_int), ("evtype", C.c_int),
                ("cookie", C.c_uint), ("data", C.c_void_p)]


class Event(C.Union):
    _fields_ = [("type", C.c_int), ("cookie", Cookie), ("pad", C.c_long * 24)]


class RawEvent(C.Structure):
    # Prefix of XIRawEvent; trailing valuators are not accessed.
    _fields_ = [("type", C.c_int), ("serial", C.c_ulong), ("send_event", C.c_int),
                ("display", C.c_void_p), ("extension", C.c_int), ("evtype", C.c_int),
                ("time", C.c_ulong), ("deviceid", C.c_int), ("sourceid", C.c_int),
                ("detail", C.c_int), ("flags", C.c_int)]


class EventMask(C.Structure):
    _fields_ = [("deviceid", C.c_int), ("mask_len", C.c_int),
                ("mask", C.POINTER(C.c_ubyte))]


def physical_press(event_type, flags):
    return event_type == RAW_KEY_PRESS and not (flags & KEY_REPEAT)


def library(name, signatures):
    path = ctypes.util.find_library(name)
    if not path:
        raise RuntimeError(f"missing system library: {name}")
    lib = C.CDLL(path)
    for symbol, result, args in signatures:
        fn = getattr(lib, symbol)
        fn.restype, fn.argtypes = result, args
    return lib


def capture():
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("DISPLAY is not set. Start Little Coder from your X11 desktop terminal.")
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        raise RuntimeError("Use an X11 session; XWayland cannot count all applications.")
    D, U, I, P = C.c_void_p, C.c_ulong, C.c_int, C.POINTER
    x = library("X11", [
        ("XOpenDisplay", D, [C.c_char_p]), ("XCloseDisplay", I, [D]),
        ("XQueryExtension", I, [D, C.c_char_p, P(I), P(I), P(I)]),
        ("XDefaultRootWindow", U, [D]), ("XConnectionNumber", I, [D]),
        ("XSync", I, [D, I]), ("XPending", I, [D]),
        ("XNextEvent", I, [D, P(Event)]),
        ("XGetEventData", I, [D, P(Cookie)]), ("XFreeEventData", None, [D, P(Cookie)]),
    ])
    xi = library("Xi", [("XIQueryVersion", I, [D, P(I), P(I)]),
                         ("XISelectEvents", I, [D, U, P(EventMask), I])])
    display = x.XOpenDisplay(None)
    if not display:
        raise RuntimeError("Cannot open X11 display. Check DISPLAY and XAUTHORITY.")
    try:
        opcode, first_event, first_error = I(), I(), I()
        if not x.XQueryExtension(display, b"XInputExtension", C.byref(opcode),
                                C.byref(first_event), C.byref(first_error)):
            raise RuntimeError("This X server does not provide XInput2")
        # XI 2.1 also delivers raw input while another application owns a grab.
        major, minor = I(2), I(1)
        if xi.XIQueryVersion(display, C.byref(major), C.byref(minor)) != 0:
            raise RuntimeError("XInput version 2.1 or newer is required")
        mask_bytes = (C.c_ubyte * 2)(0, 1 << (RAW_KEY_PRESS - 8))
        # Master devices only: selecting both master and slaves would double-count.
        mask = EventMask(1, 2, mask_bytes)  # XIAllMasterDevices
        if xi.XISelectEvents(display, x.XDefaultRootWindow(display), C.byref(mask), 1) != 0:
            raise RuntimeError("Cannot subscribe to XInput2 raw key presses")
        x.XSync(display, 0)
        print('{"ready":true}', flush=True)
        fd = x.XConnectionNumber(display)
        deadline = time.monotonic() + 1
        while True:
            if not x.XPending(display):
                select.select([fd], [], [], max(0, deadline - time.monotonic()))
            pending = 0
            while x.XPending(display):
                event = Event()
                x.XNextEvent(display, C.byref(event))
                cookie = event.cookie
                if event.type != 35 or cookie.extension != opcode.value:
                    continue
                if not x.XGetEventData(display, C.byref(cookie)):
                    continue
                try:
                    if cookie.evtype == RAW_KEY_PRESS and cookie.data:
                        raw = C.cast(cookie.data, P(RawEvent)).contents
                        pending += int(physical_press(raw.evtype, raw.flags))
                finally:
                    x.XFreeEventData(display, C.byref(cookie))
                if pending == 1000:
                    print(json.dumps({"v": 1, "keys": pending}), flush=True)
                    pending = 0
            if pending or time.monotonic() >= deadline:
                print(json.dumps({"v": 1, "keys": pending}), flush=True)
                deadline = time.monotonic() + 1
    finally:
        x.XCloseDisplay(display)


class X11Source:
    def __init__(self):
        self.process = None
        self.buffer = bytearray()
        self.pending = []

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "codr.xinput"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        )
        try:
            os.set_blocking(self.process.stdout.fileno(), False)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                ready = False
                for event in self._read():
                    if event == {"ready": True}:
                        ready = True
                    else:
                        self.pending.append(event)
                if ready:
                    return self
                if self.process.poll() is not None:
                    error = self.process.stderr.read().decode(errors="replace").strip()
                    raise RuntimeError(error or "XInput2 helper exited")
                select.select([self.process.stdout], [], [], 0.05)
            raise RuntimeError("XInput2 startup timed out")
        except BaseException:
            self.close()
            raise

    def _read(self):
        events = []
        try:
            data = os.read(self.process.stdout.fileno(), 8192)
        except BlockingIOError:
            return events
        self.buffer.extend(data)
        while b"\n" in self.buffer:
            line, _, rest = self.buffer.partition(b"\n")
            self.buffer[:] = rest
            events.append(json.loads(line))
        return events

    def fileno(self):
        return self.process.stdout.fileno()

    def drain(self, game):
        game.tick()
        events = self.pending + self._read()
        self.pending = []
        for event in events:
            game.receive(event)
        if self.process.poll() is not None:
            raise RuntimeError("Keyboard connection lost. Restart Little Coder from your X11 session.")

    def close(self):
        self.pending.clear()
        self.buffer.clear()
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process.stdout.close()
            self.process.stderr.close()
            self.process = None


if __name__ == "__main__":
    try:
        capture()
    except (RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
