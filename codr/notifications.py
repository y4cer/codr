"""Asynchronous desktop notifications; never activates a window."""

from gi.repository import Gio, GLib


def send_notification(message):
    # Async D-Bus: no shell, process spawn, modal dialog or window activation.
    def notified(connection, result):
        try:
            connection.call_finish(result)
        except GLib.Error as exc:
            print(f"Pomodoro notification unavailable: {exc.message}", flush=True)

    def connected(_source, result):
        try:
            connection = Gio.bus_get_finish(result)
            connection.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                            "org.freedesktop.Notifications", "Notify",
                            GLib.Variant("(susssasa{sv}i)", (
                                "Little Coder", 0, "little-coder", "Little Coder · Pomodoro",
                                message, [], {"desktop-entry": GLib.Variant("s", "little-coder")}, 10000)),
                            None, Gio.DBusCallFlags.NONE, 2000, None, notified)
        except GLib.Error as exc:
            print(f"Pomodoro notification unavailable: {exc.message}", flush=True)
    Gio.bus_get(Gio.BusType.SESSION, None, connected)

