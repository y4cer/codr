"""Pomodoro state machine. Monotonic time, no background or offline sessions."""

from dataclasses import asdict, dataclass, fields
from datetime import date
import math
import time


@dataclass
class PomodoroState:
    focus_minutes: int = 25
    short_minutes: int = 5
    long_minutes: int = 15
    interval: int = 4
    auto_focus: bool = False
    auto_break: bool = True
    notifications: bool = True
    bell: bool = True
    phase: str = "focus"
    duration: int = 1500
    remaining: float = 1500.0
    cycle: int = 0
    completed: int = 0
    focus_seconds: int = 0
    today: str = ""
    today_completed: int = 0
    today_seconds: int = 0

    @classmethod
    def load(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("invalid Pomodoro state")
        state = cls()
        for f in fields(cls):
            value = raw.get(f.name, getattr(state, f.name))
            if f.type is float:
                valid = type(value) in (int, float) and math.isfinite(value)
            else:
                valid = type(value) is f.type
            if not valid:
                raise ValueError(f"invalid Pomodoro field: {f.name}")
            setattr(state, f.name, value)
        if (any(not 1 <= getattr(state, key) <= 180 for key in
                ("focus_minutes", "short_minutes", "long_minutes"))
                or not 1 <= state.interval <= 12
                or state.phase not in ("focus", "short", "long")
                or not 60 <= state.duration <= 10800
                or not 0 < state.remaining <= state.duration
                or not 0 <= state.cycle <= 12
                or any(not 0 <= getattr(state, key) <= 10**15 for key in
                       ("completed", "focus_seconds", "today_completed", "today_seconds"))):
            raise ValueError("Pomodoro state out of range")
        if state.today:
            date.fromisoformat(state.today)
        return state


class Pomodoro:
    def __init__(self, state=None, clock=time.monotonic, today=date.today):
        self.state = state if state is not None else PomodoroState()
        self.clock, self.today = clock, today
        # Restarts always resume on demand; closed-app time is never credited.
        self.running = False
        self.deadline = None

    def roll_day(self):
        day = self.today().isoformat()
        if self.state.today != day:
            self.state.today = day
            self.state.today_completed = self.state.today_seconds = 0

    @property
    def label(self):
        return {"focus": "FOCUS", "short": "SHORT BREAK", "long": "LONG BREAK"}[self.state.phase]

    @property
    def display_time(self):
        seconds = math.ceil(self.state.remaining)
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    @property
    def button_label(self):
        if self.running:
            return "Pause"
        if self.state.remaining < self.state.duration:
            return "Resume"
        return "Start"

    def begin_phase(self, phase, running=False):
        s = self.state
        s.phase = phase
        s.duration = getattr(s, f"{phase}_minutes") * 60
        s.remaining = float(s.duration)
        self.running = running
        self.deadline = self.clock() + s.remaining if running else None

    def tick(self):
        """Return the finished phase once. A late callback starts one fresh phase."""
        self.roll_day()
        if not self.running:
            return None
        s = self.state
        s.remaining = max(0.0, self.deadline - self.clock())
        if s.remaining:
            return None
        finished = s.phase
        if finished == "focus":
            s.completed += 1
            s.today_completed += 1
            s.focus_seconds += s.duration
            s.today_seconds += s.duration
            s.cycle += 1
            self.begin_phase("long" if s.cycle >= s.interval else "short", s.auto_break)
        else:
            if finished == "long":
                s.cycle = 0
            self.begin_phase("focus", s.auto_focus)
        return finished

    def toggle(self):
        should_run = not self.running
        finished = self.tick()
        # Preserve the clicked action even if tick just changed the phase.
        self.running = should_run
        self.deadline = self.clock() + self.state.remaining if self.running else None
        return finished

    def skip_break(self):
        if self.state.phase == "focus":
            return False
        if self.state.phase == "long":
            self.state.cycle = 0
        self.begin_phase("focus", self.state.auto_focus)
        return True

    def reset(self):
        self.state.cycle = 0
        self.begin_phase("focus")

    def configure(self, **settings):
        allowed = {"focus_minutes", "short_minutes", "long_minutes", "interval",
                   "auto_focus", "auto_break", "notifications", "bell"}
        if not settings.keys() <= allowed:
            raise ValueError("unknown Pomodoro setting")
        # Validate before modifying anything. Current duration/remaining are kept.
        PomodoroState.load(dict(asdict(self.state), **settings))
        fresh = not self.running and self.state.remaining == self.state.duration
        for name, value in settings.items():
            setattr(self.state, name, value)
        if fresh:
            self.begin_phase(self.state.phase)
