"""GTK controls and real D-Bus notifications on disposable X11 + session bus."""

import ctypes as C
import os
from pathlib import Path
import sys
import tempfile

if not os.environ.get('LITTLE_CODER_TEST_DISPLAY') or os.environ.get('LITTLE_CODER_TEST_BUS') != '1':
    raise SystemExit('Use a disposable X display and dbus-run-session; see README.')
os.environ['DISPLAY'] = os.environ['LITTLE_CODER_TEST_DISPLAY']
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codr.app import Companion, Gtk, GLib
from gi.repository import Gio
from codr.art import ui_scale
from codr.model import Game, State
from codr.xinput import library

# A private notification server: exercises the actual asynchronous Notify call.
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
              'RequestName', GLib.Variant('(su)', ('org.freedesktop.Notifications', 0)),
              None, Gio.DBusCallFlags.NONE, 1000, None)
info = Gio.DBusNodeInfo.new_for_xml('''<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/>
<arg type="u" direction="out"/></method></interface></node>''')
notifications = []
def notified(_conn, _sender, _path, _iface, _method, args, invocation):
    notifications.append(args.unpack())
    invocation.return_value(GLib.Variant('(u)', (len(notifications),)))
registration = bus.register_object('/org/freedesktop/Notifications', info.interfaces[0], notified, None, None)

D, U, I = C.c_void_p, C.c_ulong, C.c_int
x = library('X11', [('XOpenDisplay', D, [C.c_char_p]), ('XCloseDisplay', I, [D]),
    ('XDefaultRootWindow', U, [D]), ('XSync', I, [D, I]),
    ('XCreateSimpleWindow', U, [D, U, I, I, C.c_uint, C.c_uint, C.c_uint, U, U]),
    ('XMapWindow', I, [D, U]), ('XDestroyWindow', I, [D, U]),
    ('XSetInputFocus', I, [D, U, I, U]), ('XGetInputFocus', I, [D, C.POINTER(U), C.POINTER(I)])])
xtst = library('Xtst', [('XTestFakeMotionEvent', I, [D, I, I, I, U]),
                       ('XTestFakeButtonEvent', I, [D, C.c_uint, I, U])])
connection = x.XOpenDisplay(None)
editor = x.XCreateSimpleWindow(connection, x.XDefaultRootWindow(connection), 0, 0, 100, 100, 0, 0, 0)
x.XMapWindow(connection, editor)
now = [0.0]
errors = []
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'state.json'
    game = Game(clock=lambda: now[0])
    app = Companion(game, None, path)
    app.bell.sink = 'fakesink'
    t = game.pomodoro

    def click(name):
        bx, by, bw, bh = app.renderer.buttons[name]
        _, ox, oy = app.area.get_window().get_origin()
        scale = ui_scale(app.compact)
        xtst.XTestFakeMotionEvent(connection, -1, int(ox + (bx+bw/2)*scale), int(oy+(by+bh/2)*scale), 0)
        xtst.XTestFakeButtonEvent(connection, 1, 1, 0)
        xtst.XTestFakeButtonEvent(connection, 1, 0, 0)
        x.XSync(connection, 0)

    def check(value, expected):
        assert value == expected, (value, expected)

    def set_focus():
        x.XSetInputFocus(connection, editor, 2, 0)
        x.XSync(connection, 0)

    def check_focus():
        focus, revert = U(), I()
        x.XGetInputFocus(connection, C.byref(focus), C.byref(revert))
        check(focus.value, editor)
        check(app.window.get_accept_focus(), False)

    def advance(seconds):
        now[0] += seconds
        app.update()

    def settings():
        check(app.settings.window.get_accept_focus(), True)
        app.settings.inputs['focus_minutes'].set_value(1)
        app.settings.inputs['short_minutes'].set_value(1)
        app.settings.inputs['long_minutes'].set_value(2)
        app.settings.inputs['interval'].set_value(2)
        check(app.settings.inputs['bell'].get_active(), True)
        app.settings.apply()
        check(t.state.remaining, 60)
        app.settings.window.destroy()

    steps = [set_focus, lambda: click('pomo_settings'), settings, set_focus,
        lambda: click('pomo_toggle'), lambda: check(t.running, True),
        lambda: advance(20), lambda: check(t.display_time, '00:40'),
        lambda: click('pomo_toggle'), lambda: check(t.running, False),
        lambda: advance(100), lambda: check(t.display_time, '00:40'),
        lambda: click('compact'), lambda: check(tuple(app.window.get_size()), (300, 280)),
        lambda: click('pomo_toggle'), lambda: advance(40),
        lambda: check((t.state.phase, t.state.completed), ('short', 1)),
        lambda: check(len(notifications), 1), check_focus,
        lambda: check(notifications[0][2], 'little-coder'),
        lambda: click('pomo_skip'), lambda: check(t.state.phase, 'focus'),
        lambda: check(t.running, False), lambda: click('pomo_toggle'),
        lambda: advance(60), lambda: check(t.state.phase, 'long'),
        lambda: check(len(notifications), 2), check_focus,
        lambda: advance(120), lambda: check((t.state.phase, t.running, t.state.cycle), ('focus', False, 0)),
        lambda: check(len(notifications), 3), check_focus,
        lambda: click('pomo_toggle'), lambda: advance(12),
        lambda: (app.persist(), check(State.load(path).pomodoro.remaining, 48)),
        lambda: click('pomo_settings'),
        lambda: check('Today: 2 sessions' in app.settings.stats.get_text(), True),
        lambda: app.settings.inputs['notifications'].set_active(False),
        lambda: app.settings.inputs['bell'].set_active(False),
        lambda: app.settings.apply(), lambda: app.settings.window.destroy(), set_focus,
        lambda: advance(48), lambda: check(len(notifications), 3), check_focus,
        lambda: check(game.state.progress, 0), lambda: click('quit')]
    sequence = iter(steps)
    count = [0]
    def step():
        try:
            next(sequence)()
            count[0] += 1
        except StopIteration:
            app.close()
            return False
        except Exception as exc:
            errors.append(exc)
            app.close()
            return False
        return True
    GLib.timeout_add(100, step)
    GLib.timeout_add_seconds(12, app.close)
    Gtk.main()
    if errors:
        raise errors[0]
    check(count[0], len(steps))
    restored = Game(State.load(path))
    check(restored.pomodoro.running, False)
    check(restored.pomodoro.state.completed, 3)
    check(restored.pomodoro.state.bell, False)
    assert app.bell._thread is not None and not app.bell._thread.is_alive()
bus.unregister_object(registration)
x.XDestroyWindow(connection, editor)
x.XCloseDisplay(connection)
print('PASS: GTK timer controls, compact, settings, transitions, stats, save/reload; 3 real D-Bus notifications; editor kept focus')
