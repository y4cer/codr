"""GTK3 shell for the companion. All game state is owned by the UI thread."""

import signal
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from .art import Renderer, ui_scale, window_size
from .dialogs import GoalCatalog, PomodoroSettings, SoundSettings
from .audio import AudioPlayer, PRESET_NAMES
from .bell import TimerBell
from .notifications import send_notification
from .design import dialog_css


class Companion:
    def __init__(self, game, source, save_path, compact=False, demo=False, scale=None):
        self.game, self.source, self.save_path = game, source, save_path
        self.compact, self.demo = compact, demo
        self.scale_override = scale
        self.input_watch = None
        self.renderer = Renderer()
        self.started = time.monotonic()
        self.last_save = self.started
        self.input_error = None
        self.save_error = None
        self.closed = False
        Gtk.Window.set_default_icon_name("little-coder")
        self.window = Gtk.Window(title="Little Coder")
        self.goals = GoalCatalog(self.window, game, self.changed)
        self.settings = PomodoroSettings(self.window, game.pomodoro, self.configure_pomodoro)
        self.audio = AudioPlayer(self.audio_changed, game.state.audio_preset, game.state.audio_volume)
        self.bell = TimerBell()
        self.sound_settings = SoundSettings(self.window, self.audio, self.configure_audio, self.persist)
        self.style_provider = Gtk.CssProvider()
        self.style_provider.load_from_data(dialog_css(game.state.theme))
        Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), self.style_provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window.set_wmclass("little-coder", "LittleCoder")
        self.window.set_role("little-coder")
        self.window.set_decorated(False)
        self.window.set_resizable(False)
        self.window.set_keep_above(True)
        self.window.set_focus_on_map(False)
        self.window.set_accept_focus(False)
        self.window.set_skip_taskbar_hint(True)
        self.window.set_skip_pager_hint(True)
        self.window.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.window.set_app_paintable(True)
        visual = self.window.get_screen().get_rgba_visual()
        if visual:
            self.window.set_visual(visual)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(*window_size(compact, scale))
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                             | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.area.set_has_tooltip(True)
        self.area.connect("query-tooltip", self.tooltip)
        self.area.get_accessible().set_name("Little Coder desktop companion")
        self.area.connect("draw", self.draw)
        self.area.connect("button-press-event", self.click)
        self.area.connect("motion-notify-event", self.motion)
        self.area.connect("leave-notify-event", self.leave)
        self.window.connect("delete-event", lambda *_: self.close())
        self.window.connect("destroy", lambda *_: self.close())
        self.window.connect("realize", self.apply_focus_policy)
        self.window.connect("map", self.apply_focus_policy)
        self.window.add(self.area)
        self.window.show_all()
        self.position()
        if self.source:
            # Handshake may already have consumed the first input events.
            self.poll_input()
        if self.source:
            self.input_watch = GLib.io_add_watch(
                self.source.fileno(), GLib.PRIORITY_DEFAULT,
                GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
                self.input_ready,
            )
        self.animation_timer = GLib.timeout_add(100, self.update)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.close)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self.close)

    def apply_focus_policy(self, window):
        # A separate X connection needs the just-created GDK window flushed first.
        gdk_window = window.get_window()
        if gdk_window is None or "X11" not in gdk_window.__gtype__.name:
            return
        gi.require_version("GdkX11", "3.0")
        from gi.repository import GdkX11
        from .window_policy import remove_take_focus
        window.get_display().sync()
        remove_take_focus(window.get_display().get_name(), GdkX11.X11Window.get_xid(gdk_window))

    def position(self):
        display = self.window.get_display()
        monitor = display.get_monitor_at_window(self.window.get_window()) or display.get_primary_monitor()
        if monitor:
            work = monitor.get_workarea()
            width, height = window_size(self.compact, self.scale_override)
            self.window.move(work.x + max(0, work.width - width - 24),
                             work.y + max(0, work.height - height - 24))

    def draw(self, _area, ctx):
        ctx.scale(ui_scale(self.compact, self.scale_override), ui_scale(self.compact, self.scale_override))
        self.renderer.draw(ctx, self.game, time.monotonic() - self.started,
                           self.compact, self.demo, error=self.error,
                           sound_enabled=self.audio.enabled,
                           sound_label=PRESET_NAMES[self.audio.preset], sound_error=self.audio.error)
        return False

    def input_ready(self, *_):
        self.poll_input()
        self.area.queue_draw()
        self.goals.refresh()
        if not self.source:
            self.input_watch = None
            return False
        return True

    def poll_input(self):
        try:
            self.source.drain(self.game)
        except (RuntimeError, OSError) as exc:
            self.input_error = str(exc)
            self.game.notice = self.input_error
            self.source.close()
            self.source = None
            self.game.paused = True
            print(self.input_error, flush=True)

    @property
    def error(self):
        return self.save_error or self.input_error

    def persist(self):
        # Back off on failure too; an unwritable file must not cause 10 retries/s.
        self.last_save = time.monotonic()
        if self.save_path:
            try:
                self.game.state.save(self.save_path)
                self.save_error = None
            except (OSError, ValueError) as exc:
                self.save_error = f"Cannot save: {exc}"
                print(self.save_error, flush=True)

    def update(self):
        if self.closed:
            return False
        self.advance_pomodoro()
        self.game.tick()
        if self.demo:
            if int(time.monotonic() - self.started) % 12 < 9:
                self.game.receive({"v": 1, "keys": 1})
            else:
                self.game.receive({"v": 1, "keys": 0})
        if time.monotonic() - self.last_save >= 10:
            self.persist()
        self.goals.refresh()
        self.settings.refresh()
        self.area.queue_draw()
        return True

    def changed(self):
        self.persist()
        self.goals.refresh()
        self.settings.refresh()
        self.area.queue_draw()

    def configure_pomodoro(self, settings, restart):
        self.advance_pomodoro()
        self.game.pomodoro.configure(**settings)
        if restart:
            self.game.pomodoro.reset()
        self.changed()

    def configure_audio(self, **values):
        self.audio.configure(**values)
        self.game.state.audio_preset = self.audio.preset
        self.game.state.audio_volume = self.audio.volume
        self.audio_changed()

    def audio_changed(self):
        if not self.closed:
            self.sound_settings.refresh()
            self.area.queue_draw()

    def action(self, name):
        if name == "quit":
            self.close()
            return
        if name != "pomo_toggle":
            self.advance_pomodoro()
        if name == "pause":
            self.game.toggle_pause()
        elif name == "upgrade":
            self.game.upgrade()
        elif name == "project":
            self.goals.show()
        elif name == "long_goals":
            self.goals.show(long_term=True)
        elif name == "view":
            self.game.state.long_view = 1 - self.game.state.long_view
        elif name == "theme":
            self.game.state.theme = (self.game.state.theme + 1) % 3
            self.style_provider.load_from_data(dialog_css(self.game.state.theme))
        elif name == "pomo_toggle":
            finished = self.game.pomodoro.toggle()
            if finished:
                self.notify_pomodoro(finished)
        elif name == "pomo_skip":
            self.game.pomodoro.skip_break()
        elif name == "pomo_reset":
            self.game.pomodoro.reset()
        elif name == "pomo_settings":
            self.settings.show()
        elif name == "sound":
            self.sound_settings.show()
        elif name == "sound_toggle":
            self.configure_audio(enabled=not self.audio.enabled)
        elif name == "compact":
            self.compact = not self.compact
            size = window_size(self.compact, self.scale_override)
            self.area.set_size_request(*size)
            self.window.resize(*size)
        self.changed()

    def advance_pomodoro(self):
        finished = self.game.pomodoro.tick()
        if finished:
            self.notify_pomodoro(finished)
            self.persist()

    def notify_pomodoro(self, finished):
        timer = self.game.pomodoro
        s = timer.state
        if finished == "focus":
            message = f"Focus complete! Take a {s.duration // 60}-minute {'long ' if s.phase == 'long' else ''}break."
        else:
            message = "Break complete. Time for your next focus session."
        if not timer.running:
            message += " Press Start when ready."
        self.game.notice = message
        if self.demo:
            return
        if s.bell:
            self.bell.ring()
        if s.notifications:
            send_notification(message)

    def click(self, _area, event):
        if event.button == 3:
            self.menu(event)
        elif event.button in (1, 2):
            scale = ui_scale(self.compact, self.scale_override)
            action = self.renderer.hit(event.x / scale, event.y / scale)
            if event.button == 2:
                if action == "sound":
                    self.action("sound_toggle")
            elif action:
                self.action(action)
            else:
                self.window.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
        return True

    def motion(self, _area, event):
        scale = ui_scale(self.compact, self.scale_override)
        self.renderer.hover = self.renderer.hit(event.x / scale, event.y / scale)
        cursor = Gdk.Cursor.new_from_name(self.window.get_display(), "pointer" if self.renderer.hover else "default")
        self.area.get_window().set_cursor(cursor)
        self.area.queue_draw()
        return False

    def tooltip(self, _area, x, y, keyboard, tooltip):
        scale = ui_scale(self.compact, self.scale_override)
        action = self.renderer.hit(x / scale, y / scale)
        if action:
            label = self.renderer.tooltips.get(action)
        elif self.error:
            label = self.error
        elif y / scale >= (300 if self.compact else 416):
            long_view = self.compact and self.game.state.long_view
            goal = self.game.long_goal if long_view else self.game.project
            stage = self.game.long_stage if long_view else self.game.stage
            label = f"{goal.title}\n{goal.pitch}\n{stage}"
        else:
            label = "Drag the room to move · Right click for controls"
        tooltip.set_text(label)
        return True

    def leave(self, *_):
        self.renderer.hover = None
        self.area.queue_draw()

    def menu(self, event):
        menu = Gtk.Menu()
        for label, action in (("Resume" if self.game.paused else "Pause", "pause"),
                              ("Expand" if self.compact else "Compact mode", "compact"),
                              ("Change room colors", "theme"), ("Upgrade tools", "upgrade"),
                              ("Browse small projects", "project"), ("Long-term goals", "long_goals"),
                              ("Switch compact progress", "view"), ("Pomodoro settings", "pomo_settings"),
                              ("Sound settings", "sound"),
                              ("Stop sound" if self.audio.enabled else "Play sound", "sound_toggle"),
                              ("Quit", "quit")):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _item, name=action: self.action(name))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(event)

    def close(self):
        if self.closed:
            return False
        self.closed = True
        if self.animation_timer is not None:
            GLib.source_remove(self.animation_timer)
            self.animation_timer = None
        if self.input_watch is not None:
            GLib.source_remove(self.input_watch)
            self.input_watch = None
        self.goals.close()
        self.settings.close()
        self.sound_settings.close()
        self.bell.close()
        self.audio.close()
        if self.source:
            self.source.close()
            self.source = None
        self.game.tick()
        self.game.pomodoro.tick()
        self.persist()
        Gtk.StyleContext.remove_provider_for_screen(self.window.get_screen(), self.style_provider)
        self.window.destroy()
        if Gtk.main_level():
            Gtk.main_quit()
        return False


def run(game, source, save_path, compact=False, demo=False, quit_after=None, scale=None):
    ok, _ = Gtk.init_check()
    if not ok:
        raise RuntimeError("Cannot open the graphical display. Run ./run.sh from your X11 desktop terminal.")
    app = Companion(game, source, save_path, compact, demo, scale)
    if quit_after:
        GLib.timeout_add(int(quit_after * 1000), app.close)
    try:
        Gtk.main()
    finally:
        app.close()
