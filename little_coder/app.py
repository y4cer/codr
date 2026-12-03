"""GTK3 shell for the companion. All game state is owned by the UI thread."""

import signal
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk
import cairo

from .art import Renderer, ui_scale, window_size
from .goals import PROJECTS, LONG_GOALS
from .design import dialog_css


class Companion:
    def __init__(self, game, source, save_path, compact=False, demo=False, source_name="X11", scale=None):
        self.game, self.source, self.save_path = game, source, save_path
        self.compact, self.demo, self.source_name = compact, demo, source_name
        self.scale_override = scale
        self.input_watch = None
        self.goal_window = None
        self.pomo_window = None
        self.goal_signature = None
        self.goal_buttons = {}
        self.long_buttons = {}
        self.long_labels = {}
        self.renderer = Renderer()
        self.started = time.monotonic()
        self.last_save = self.started
        self.error = None
        self.closed = False
        Gtk.Window.set_default_icon_name("little-coder")
        self.window = Gtk.Window(title="Little Coder")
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
        if source and hasattr(source, "fileno"):
            self.input_watch = GLib.io_add_watch(
                source.fileno(), GLib.PRIORITY_DEFAULT,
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
                           self.compact, self.source_name, self.demo)
        return False

    def input_ready(self, *_):
        self.poll_input()
        self.area.queue_draw()
        self.refresh_goals()
        if not self.source:
            self.input_watch = None
            return False
        return True

    def poll_input(self):
        try:
            self.source.drain(self.game)
        except (RuntimeError, OSError) as exc:
            self.error = str(exc)
            self.game.notice = self.error
            self.source.close()
            self.source = None
            self.game.paused = True
            print(self.error, flush=True)

    def persist(self):
        if self.save_path:
            try:
                self.game.state.save(self.save_path)
                self.last_save = time.monotonic()
            except OSError as exc:
                self.error = f"Cannot save: {exc}"
                self.game.notice = "Save failed. Check terminal for details."
                print(self.error, flush=True)

    def update(self):
        if self.closed:
            return False
        self.advance_pomodoro()
        if self.source:
            if self.input_watch is None:
                self.poll_input()
            else:
                self.game.tick()
        elif self.demo:
            self.game.tick()
            if int(time.monotonic() - self.started) % 12 < 9:
                self.game.receive({"v": 1, "keys": 1, "saves": 0})
            else:
                self.game.receive({"v": 1, "keys": 0, "saves": 0})
        if time.monotonic() - self.last_save >= 10:
            self.persist()
        self.refresh_goals()
        self.refresh_pomodoro()
        self.area.queue_draw()
        return True

    def action(self, name):
        if name == "quit":
            self.close()
            return
        self.advance_pomodoro()
        if name == "pause":
            self.game.toggle_pause()
        elif name == "upgrade":
            self.game.upgrade()
        elif name == "project":
            self.show_goals()
        elif name == "long_goals":
            self.show_goals(long_term=True)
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
            self.show_pomodoro()
        elif name == "compact":
            self.compact = not self.compact
            size = window_size(self.compact, self.scale_override)
            self.area.set_size_request(*size)
            self.window.resize(*size)
        self.persist()
        self.refresh_pomodoro()
        self.area.queue_draw()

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
        if self.demo or not s.notifications:
            return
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

    def show_pomodoro(self):
        if self.pomo_window:
            self.pomo_window.present()
            return
        win = Gtk.Window(title="Little Coder — Pomodoro", transient_for=self.window)
        win.get_style_context().add_class("little-coder-dialog")
        win.set_keep_above(True)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        title = Gtk.Label(label="Make room for focus", xalign=0)
        title.get_style_context().add_class("section-title")
        outer.pack_start(title, False, False, 0)
        self.pomo_stats = Gtk.Label(xalign=0)
        outer.pack_start(self.pomo_stats, False, False, 0)
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        self.pomo_inputs = {}
        s = self.game.pomodoro.state
        for row, (key, label, maximum) in enumerate((
                ("focus_minutes", "Focus · minutes", 180),
                ("short_minutes", "Short break · minutes", 180),
                ("long_minutes", "Long break · minutes", 180),
                ("interval", "Sessions before long break", 12))):
            spin = Gtk.SpinButton.new_with_range(1, maximum, 1)
            spin.set_value(getattr(s, key))
            self.pomo_inputs[key] = spin
            grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
            grid.attach(spin, 1, row, 1, 1)
        outer.pack_start(grid, False, False, 0)
        for key, label in (("auto_break", "Start breaks automatically"),
                           ("auto_focus", "Start focus sessions automatically"),
                           ("notifications", "Desktop notifications")):
            check = Gtk.CheckButton(label=label)
            check.set_active(getattr(s, key))
            self.pomo_inputs[key] = check
            outer.pack_start(check, False, False, 0)
        note = Gtk.Label(label="An interval already started keeps its remaining time.\nApply & restart starts a fresh, paused focus cycle.\nClosing the app saves the timer; reopen and press Resume.", xalign=0)
        note.get_style_context().add_class("dim-label")
        outer.pack_start(note, False, False, 0)
        controls = Gtk.Box(spacing=8)
        for label, callback in (("Apply & restart", self.restart_pomodoro),
                                ("Apply", self.apply_pomodoro),
                                ("Close", lambda *_: win.destroy())):
            button = Gtk.Button(label=label)
            if label == "Apply":
                button.get_style_context().add_class("suggested-action")
            button.connect("clicked", callback)
            controls.pack_start(button, True, True, 0)
        outer.pack_start(controls, False, False, 0)
        win.add(outer)
        win.connect("destroy", self.pomodoro_closed)
        self.pomo_window = win
        self.refresh_pomodoro()
        win.show_all()

    def apply_pomodoro(self, *_):
        self.advance_pomodoro()
        settings = {key: widget.get_value_as_int() if isinstance(widget, Gtk.SpinButton)
                    else widget.get_active() for key, widget in self.pomo_inputs.items()}
        self.game.pomodoro.configure(**settings)
        self.persist()
        self.refresh_pomodoro()
        self.area.queue_draw()

    def restart_pomodoro(self, *_):
        self.apply_pomodoro()
        self.action("pomo_reset")

    def refresh_pomodoro(self):
        if self.pomo_window:
            timer = self.game.pomodoro
            s = timer.state
            self.pomo_stats.set_text(f"{timer.label}  {timer.display_time} · {'running' if timer.running else 'paused'}\n"
                                     f"Today: {s.today_completed} sessions · {s.today_seconds // 60} focused min\n"
                                     f"All time: {s.completed} sessions · {s.focus_seconds // 60} focused min")

    def pomodoro_closed(self, *_):
        self.pomo_window = None

    def click(self, _area, event):
        if event.button == 3:
            self.menu(event)
        elif event.button == 1:
            scale = ui_scale(self.compact, self.scale_override)
            action = self.renderer.hit(event.x / scale, event.y / scale)
            if action:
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
                              ("Quit", "quit")):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _item, name=action: self.action(name))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(event)

    def show_goals(self, long_term=False):
        if self.goal_window:
            self.goal_notebook.set_current_page(1 if long_term else 0)
            self.goal_window.present()
            return
        win = Gtk.Window(title="Little Coder — the journey", transient_for=self.window)
        win.get_style_context().add_class("little-coder-dialog")
        win.set_default_size(440, 540)
        win.set_keep_above(True)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        heading = Gtk.Label(label="Build something that matters", xalign=0)
        heading.get_style_context().add_class("section-title")
        outer.pack_start(heading, False, False, 0)
        label = Gtk.Label(label="24 small projects + 8 long-term goals\nLong goals count real presses, without tool bonuses.", xalign=0)
        label.get_style_context().add_class("dim-label")
        outer.pack_start(label, False, False, 0)
        auto = Gtk.Button(label="Follow small projects automatically")
        auto.connect("clicked", lambda *_: self.pick_goal(-1))
        outer.pack_start(auto, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroll.add(rows)
        notebook = Gtk.Notebook()
        notebook.append_page(scroll, Gtk.Label(label="Small projects"))
        self.goal_notebook = notebook
        outer.pack_start(notebook, True, True, 0)
        chapter = None
        self.goal_buttons = {}
        for i, project in enumerate(PROJECTS):
            if project.chapter != chapter:
                chapter = project.chapter
                title = Gtk.Label(xalign=0)
                title.set_markup(f"<b>{GLib.markup_escape_text(chapter.upper())}</b>")
                rows.pack_start(title, False, False, 8)
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            heading = Gtk.Box(spacing=8)
            title = Gtk.Label(label=f"{i + 1:02d}. {project.title}", xalign=0)
            heading.pack_start(title, True, True, 0)
            button = Gtk.Button()
            button.connect("clicked", lambda _, index=i: self.pick_goal(index))
            heading.pack_end(button, False, False, 0)
            self.goal_buttons[i] = button
            row.pack_start(heading, False, False, 0)
            pitch = Gtk.Label(label=project.pitch, xalign=0)
            pitch.set_line_wrap(True)
            row.pack_start(pitch, False, False, 0)
            row.pack_start(Gtk.Label(label=f"{project.target:,} work · {project.reward} coins", xalign=0), False, False, 0)
            expander = Gtk.Expander(label="Four steps to ship")
            steps = Gtk.Label(label="\n".join(f"{n + 1}. {stage}" for n, stage in enumerate(project.stages)), xalign=0)
            expander.add(steps)
            row.pack_start(expander, False, False, 0)
            rows.pack_start(row, False, False, 0)
        long_scroll = Gtk.ScrolledWindow()
        long_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        long_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin=10)
        long_scroll.add(long_rows)
        self.long_buttons, self.long_labels = {}, {}
        for i, goal in enumerate(LONG_GOALS):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            title = Gtk.Label(xalign=0)
            title.set_markup(f"<b>{GLib.markup_escape_text(goal.title)}</b>")
            row.pack_start(title, False, False, 0)
            pitch = Gtk.Label(label=goal.pitch, xalign=0)
            pitch.set_line_wrap(True)
            row.pack_start(pitch, False, False, 0)
            progress = Gtk.Label(xalign=0)
            row.pack_start(progress, False, False, 0)
            self.long_labels[i] = progress
            expander = Gtk.Expander(label=f"{len(goal.stages)} milestones")
            stage_text = Gtk.Label(label="\n".join(f"{n + 1}. {s}" for n, s in enumerate(goal.stages)), xalign=0)
            expander.add(stage_text)
            row.pack_start(expander, False, False, 0)
            button = Gtk.Button()
            button.connect("clicked", lambda _, index=i: self.pick_long_goal(index))
            self.long_buttons[i] = button
            row.pack_start(button, False, False, 0)
            long_rows.pack_start(row, False, False, 0)
        notebook.append_page(long_scroll, Gtk.Label(label="Long term"))
        win.add(outer)
        win.connect("destroy", self.goals_closed)
        self.goal_window = win
        self.goal_signature = None
        self.refresh_goals()
        win.show_all()
        notebook.set_current_page(1 if long_term else 0)

    def pick_long_goal(self, index):
        if self.game.select_long_goal(index):
            self.persist()
            self.area.queue_draw()
            if self.goal_window:
                self.goal_window.destroy()

    def pick_goal(self, index):
        if self.game.queue_project(index):
            self.persist()
            self.area.queue_draw()
            if self.goal_window:
                self.goal_window.destroy()

    def goals_closed(self, *_):
        self.goal_window = None
        self.goal_buttons = {}
        self.long_buttons = {}
        self.long_labels = {}

    def refresh_goals(self):
        if not self.goal_window:
            return
        s = self.game.state
        signature = (s.project, s.unlocked, s.queued_project, s.completed, s.progress == 0,
                     s.long_goal, tuple(s.long_progress))
        if signature == self.goal_signature:
            return
        self.goal_signature = signature
        for i, button in self.goal_buttons.items():
            label = ("Locked" if i > s.unlocked else "On the desk" if i == s.project
                     else "Queued" if i == s.queued_project else "Replay" if s.completed & (1 << i)
                     else "Start" if s.progress == 0 else "Queue")
            button.set_label(label)
            button.set_sensitive(i <= s.unlocked and i != s.project)
        for i, button in self.long_buttons.items():
            progress, goal = s.long_progress[i], LONG_GOALS[i]
            button.set_label("Completed" if progress == goal.target else "Active" if i == s.long_goal else "Continue this goal")
            self.long_labels[i].set_text(f"{progress:,} / {goal.target:,} real presses")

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
        if self.goal_window:
            self.goal_window.destroy()
        if self.pomo_window:
            self.pomo_window.destroy()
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


def run(game, source, save_path, compact=False, demo=False, source_name="X11", quit_after=None, scale=None):
    ok, _ = Gtk.init_check()
    if not ok:
        raise RuntimeError("Cannot open the graphical display. Run ./run.sh from your X11 desktop terminal.")
    app = Companion(game, source, save_path, compact, demo, source_name, scale)
    if quit_after:
        GLib.timeout_add(int(quit_after * 1000), app.close)
    try:
        Gtk.main()
    finally:
        app.close()
