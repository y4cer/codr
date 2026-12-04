"""Focusable GTK dialogs. Main-window lifecycle and persistence stay in app.py."""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from .goals import PROJECTS, LONG_GOALS
from .audio import PRESET_NAMES


class SoundSettings:
    def __init__(self, parent, player, on_change, on_close):
        self.parent, self.player = parent, player
        self.on_change, self.on_close = on_change, on_close
        self.window = None
        self.refreshing = False

    def show(self):
        if self.window:
            self.window.present()
            return
        win = Gtk.Window(title="Little Coder — Sound", transient_for=self.parent)
        win.get_style_context().add_class("little-coder-dialog")
        win.set_keep_above(True)
        win.set_resizable(False)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=18)
        row = Gtk.Box(spacing=24)
        title = Gtk.Label(label="Background sound", xalign=0)
        title.get_style_context().add_class("section-title")
        row.pack_start(title, True, True, 0)
        self.switch = Gtk.Switch()
        self.switch.get_accessible().set_name("Play background sound")
        self.switch.connect("notify::active", lambda w, _p: self.change(enabled=w.get_active()))
        row.pack_end(self.switch, False, False, 0)
        outer.pack_start(row, False, False, 0)
        self.presets = []
        for i, name in enumerate(PRESET_NAMES):
            radio = Gtk.RadioButton.new_with_label_from_widget(self.presets[0] if self.presets else None, name)
            radio.connect("toggled", lambda w, index=i: self.change(preset=index) if w.get_active() else None)
            outer.pack_start(radio, False, False, 0)
            self.presets.append(radio)
        label = Gtk.Label(label="Volume", xalign=0)
        outer.pack_start(label, False, False, 0)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume.set_digits(0)
        self.volume.set_value_pos(Gtk.PositionType.RIGHT)
        self.volume.get_accessible().set_name("Sound volume")
        self.volume.connect("value-changed", lambda w: self.change(volume=round(w.get_value())))
        outer.pack_start(self.volume, False, False, 0)
        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        self.status.set_max_width_chars(38)
        outer.pack_start(self.status, False, False, 0)
        note = Gtk.Label(label="Use headphones for Soft tone.\nSound starts only when you turn it on.", xalign=0)
        note.get_style_context().add_class("dim-label")
        outer.pack_start(note, False, False, 0)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: win.destroy())
        outer.pack_start(close, False, False, 0)
        win.connect("key-press-event", self._key)
        win.connect("destroy", self._closed)
        win.add(outer)
        self.window = win
        self.refresh()
        win.show_all()

    def _key(self, _window, event):
        if event.keyval == 0xff1b:  # Escape; explicit settings are focusable.
            self.close()
            return True
        return False

    def change(self, **values):
        if not self.refreshing:
            self.on_change(**values)

    def refresh(self):
        if not self.window:
            return
        self.refreshing = True
        try:
            self.switch.set_active(self.player.enabled)
            self.presets[self.player.preset].set_active(True)
            self.volume.set_value(self.player.volume)
            self.status.set_text(self.player.error or self.player.status)
        finally:
            self.refreshing = False

    def close(self):
        if self.window:
            self.window.destroy()

    def _closed(self, *_):
        self.window = None
        self.on_close()


class PomodoroSettings:
    def __init__(self, parent, timer, on_apply):
        self.parent = parent
        self.timer = timer
        self.on_apply = on_apply
        self.window = None
        self.inputs = {}
        self.stats = None

    def close(self):
        if self.window:
            self.window.destroy()

    def show(self):
        if self.window:
            self.window.present()
            return
        win = Gtk.Window(title="Little Coder — Pomodoro", transient_for=self.parent)
        win.get_style_context().add_class("little-coder-dialog")
        win.set_keep_above(True)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        title = Gtk.Label(label="Make room for focus", xalign=0)
        title.get_style_context().add_class("section-title")
        outer.pack_start(title, False, False, 0)
        self.stats = Gtk.Label(xalign=0)
        outer.pack_start(self.stats, False, False, 0)
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        self.inputs = {}
        s = self.timer.state
        for row, (key, label, maximum) in enumerate((
                ("focus_minutes", "Focus · minutes", 180),
                ("short_minutes", "Short break · minutes", 180),
                ("long_minutes", "Long break · minutes", 180),
                ("interval", "Sessions before long break", 12))):
            spin = Gtk.SpinButton.new_with_range(1, maximum, 1)
            spin.set_value(getattr(s, key))
            self.inputs[key] = spin
            grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
            grid.attach(spin, 1, row, 1, 1)
        outer.pack_start(grid, False, False, 0)
        for key, label in (("auto_break", "Start breaks automatically"),
                           ("auto_focus", "Start focus sessions automatically"),
                           ("notifications", "Desktop notifications"),
                           ("bell", "Bell when an interval ends")):
            check = Gtk.CheckButton(label=label)
            check.set_active(getattr(s, key))
            self.inputs[key] = check
            outer.pack_start(check, False, False, 0)
        note = Gtk.Label(label="An interval already started keeps its remaining time.\nApply & restart starts a fresh, paused focus cycle.\nClosing the app saves the timer; reopen and press Resume.", xalign=0)
        note.get_style_context().add_class("dim-label")
        outer.pack_start(note, False, False, 0)
        controls = Gtk.Box(spacing=8)
        for label, callback in (("Apply & restart", self.restart),
                                ("Apply", self.apply),
                                ("Close", lambda *_: win.destroy())):
            button = Gtk.Button(label=label)
            if label == "Apply":
                button.get_style_context().add_class("suggested-action")
            button.connect("clicked", callback)
            controls.pack_start(button, True, True, 0)
        outer.pack_start(controls, False, False, 0)
        win.add(outer)
        win.connect("destroy", self._closed)
        self.window = win
        self.refresh()
        win.show_all()

    def values(self):
        return {key: widget.get_value_as_int() if isinstance(widget, Gtk.SpinButton)
                else widget.get_active() for key, widget in self.inputs.items()}

    def apply(self, *_):
        self.on_apply(self.values(), False)

    def restart(self, *_):
        self.on_apply(self.values(), True)

    def refresh(self):
        if self.window:
            timer = self.timer
            s = timer.state
            text = (f"{timer.label}  {timer.display_time} · {'running' if timer.running else 'paused'}\n"
                    f"Today: {s.today_completed} sessions · {s.today_seconds // 60} focused min\n"
                    f"All time: {s.completed} sessions · {s.focus_seconds // 60} focused min")
            if self.stats.get_text() != text:
                self.stats.set_text(text)

    def _closed(self, *_):
        self.window = None
        self.inputs = {}
        self.stats = None


class GoalCatalog:
    def __init__(self, parent, game, on_change):
        self.parent = parent
        self.game = game
        self.on_change = on_change
        self.window = None
        self.buttons = {}
        self.long_buttons = {}
        self.long_labels = {}
        self.signature = None

    def close(self):
        if self.window:
            self.window.destroy()

    def show(self, long_term=False):
        if self.window:
            self.notebook.set_current_page(1 if long_term else 0)
            self.window.present()
            return
        win = Gtk.Window(title="Little Coder — the journey", transient_for=self.parent)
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
        self.notebook = notebook
        outer.pack_start(notebook, True, True, 0)
        chapter = None
        self.buttons = {}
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
            self.buttons[i] = button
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
        win.connect("destroy", self._closed)
        self.window = win
        self.signature = None
        self.refresh()
        win.show_all()
        notebook.set_current_page(1 if long_term else 0)

    def pick_long_goal(self, index):
        if self.game.select_long_goal(index):
            self.on_change()
            if self.window:
                self.window.destroy()

    def pick_goal(self, index):
        if self.game.queue_project(index):
            self.on_change()
            if self.window:
                self.window.destroy()

    def _closed(self, *_):
        self.window = None
        self.buttons = {}
        self.long_buttons = {}
        self.long_labels = {}

    def refresh(self):
        if not self.window:
            return
        s = self.game.state
        signature = (s.project, s.unlocked, s.queued_project, s.completed, s.progress == 0,
                     s.long_goal, tuple(s.long_progress))
        if signature == self.signature:
            return
        self.signature = signature
        for i, button in self.buttons.items():
            button.set_label(self.project_label(i))
            button.set_sensitive(i <= s.unlocked and i != s.project)
        for i, button in self.long_buttons.items():
            progress, goal = s.long_progress[i], LONG_GOALS[i]
            if progress == goal.target:
                label = "Completed"
            elif i == s.long_goal:
                label = "Active"
            else:
                label = "Continue this goal"
            button.set_label(label)
            self.long_labels[i].set_text(f"{progress:,} / {goal.target:,} real presses")

    def project_label(self, index):
        state = self.game.state
        if index > state.unlocked:
            return "Locked"
        if index == state.project:
            return "On the desk"
        if index == state.queued_project:
            return "Queued"
        if state.completed & (1 << index):
            return "Replay"
        return "Start" if state.progress == 0 else "Queue"

