"""Game rules and atomic saves. No editor content is accepted or stored."""

from dataclasses import asdict, dataclass, field, fields
import json
import math
import os
from pathlib import Path
import tempfile
import time


from .goals import PROJECTS, LONG_GOALS
from .pomodoro import Pomodoro, PomodoroState

THEMES = ("midnight", "forest", "plum")


def state_path():
    root = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(root) / "little-coder" / "state.json"


@dataclass
class State:
    version: int = 2
    coins: int = 0
    shipped: int = 0
    tools: int = 0
    project: int = 0
    queued_project: int = -1
    unlocked: int = 0
    completed: int = 0
    progress: int = 0
    active_seconds: float = 0.0
    keys: int = 0
    theme: int = 0
    long_goal: int = 0
    long_view: int = 0
    audio_preset: int = 0
    audio_volume: int = 50
    long_progress: list = field(default_factory=lambda: [0] * len(LONG_GOALS))
    pomodoro: PomodoroState = field(default_factory=PomodoroState)

    @classmethod
    def load(cls, path):
        path = Path(path)
        if not path.exists():
            return cls()
        return cls.from_dict(json.loads(path.read_text()))

    @classmethod
    def from_dict(cls, raw):
        """Validate and migrate a decoded save before constructing game state."""
        if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] not in (1, 2):
            raise ValueError("unsupported save format")
        legacy = raw["version"] == 1
        clean = {}
        for field in fields(cls):
            if field.name in ("long_progress", "pomodoro"):
                continue
            value = raw.get(field.name, field.default)
            if type(value) not in (int, float) or not -1 <= value <= 10**15 or not math.isfinite(value):
                raise ValueError(f"invalid save field: {field.name}")
            if value < 0 and field.name != "queued_project":
                raise ValueError(f"negative save field: {field.name}")
            if field.type is int and type(value) is not int and not (legacy and field.name == "progress"):
                raise ValueError(f"invalid integer field: {field.name}")
            clean[field.name] = value
        state = cls(**clean)
        state.pomodoro = PomodoroState.load(raw.get("pomodoro", {}))
        progress = raw.get("long_progress", [0] * len(LONG_GOALS))
        if (not isinstance(progress, list) or len(progress) != len(LONG_GOALS)
                or any(type(n) is not int or not 0 <= n <= goal.target
                       for n, goal in zip(progress, LONG_GOALS))):
            raise ValueError("invalid long-term progress")
        state.long_progress = progress
        if state.long_goal not in range(len(LONG_GOALS)) or state.long_view not in (0, 1):
            raise ValueError("invalid long-term goal")
        if state.audio_preset not in range(3) or state.audio_volume not in range(101):
            raise ValueError("invalid sound settings")
        if legacy:
            mapping, targets = (0, 12, 7), (120, 360, 720)
            old = state.project
            queue = raw.get("queued_project", old)
            if old not in range(3) or queue not in range(3) or not 0 <= state.progress < targets[old]:
                raise ValueError("invalid legacy project")
            state.project = mapping[old]
            state.progress = int(state.progress / targets[old] * PROJECTS[state.project].target)
            state.queued_project = mapping[queue] if queue != old else -1
            state.unlocked = max(state.project, state.queued_project, min(state.shipped, len(PROJECTS) - 1))
            state.version = 2
        if (state.project not in range(len(PROJECTS)) or state.theme >= len(THEMES)
                or state.tools > 10 or state.unlocked not in range(len(PROJECTS))
                or state.queued_project not in range(-1, len(PROJECTS))
                or state.completed >= 1 << len(PROJECTS)):
            raise ValueError("save field out of range")
        if max(state.project, state.queued_project) > state.unlocked:
            raise ValueError("project is not unlocked")
        if not 0 <= state.progress < PROJECTS[state.project].target:
            raise ValueError("invalid project progress")
        return state

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        previous = None
        if path.exists():
            previous = path.read_bytes()
            raw = json.loads(previous)
            # Do not silently overwrite a file corrupted after the app started.
            self.from_dict(raw)
            if raw["version"] != 1:
                previous = None
        # Keep the original seconds-based save on the first v2 write.
        if previous is not None:
            backup = path.with_name(path.name + ".v1.bak")
            try:
                backup_fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(backup_fd, "wb") as stream:
                    stream.write(previous)
                    stream.flush()
                    os.fsync(stream.fileno())
        fd, tmp = tempfile.mkstemp(prefix=".state-", dir=path.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(asdict(self), stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


class Game:
    """Every key gives integer work points immediately; time only drives statistics."""

    def __init__(self, state=None, clock=time.monotonic):
        self.state = state or State()
        self.clock = clock
        now = clock()
        self.last_tick = now
        self.last_activity = -math.inf
        self.last_seen = -math.inf
        self.shipped_at = -math.inf
        self.session_seconds = 0.0
        self.paused = False
        self.notice = "You type. Your little coder builds."
        self.pomodoro = Pomodoro(self.state.pomodoro, clock=clock)

    @property
    def connected(self):
        return self.clock() - self.last_seen < 4

    @property
    def active(self):
        return not self.paused and self.clock() - self.last_activity < 5

    @property
    def upgrade_cost(self):
        return 40 * (self.state.tools + 1)

    @property
    def speed(self):
        return 1 + self.state.tools

    @property
    def project(self):
        return PROJECTS[self.state.project]

    @property
    def stage_index(self):
        return min(3, self.state.progress * 4 // self.project.target)

    @property
    def stage(self):
        return self.project.stages[self.stage_index]

    @property
    def unique_completed(self):
        return self.state.completed.bit_count()

    @property
    def long_goal(self):
        return LONG_GOALS[self.state.long_goal]

    @property
    def long_progress(self):
        return self.state.long_progress[self.state.long_goal]

    @property
    def long_stage_index(self):
        return min(len(self.long_goal.stages) - 1,
                   self.long_progress * len(self.long_goal.stages) // self.long_goal.target)

    @property
    def long_stage(self):
        if self.long_progress == self.long_goal.target:
            return "Completed! Choose another long-term goal."
        return self.long_goal.stages[self.long_stage_index]

    def select_long_goal(self, index):
        if type(index) is not int or index not in range(len(LONG_GOALS)):
            return False
        self.state.long_goal = index
        self.state.long_view = 1
        self.notice = f"Long-term: {self.long_goal.title}. Every real press counts."
        return True

    def queue_project(self, index):
        if type(index) is not int or index not in range(-1, self.state.unlocked + 1):
            return False
        self.state.queued_project = index
        if index >= 0 and self.state.progress == 0:
            self.state.project = index
            self.state.queued_project = -1
        self.notice = ("Follow the journey, one project at a time." if index == -1
                       else f"Next: {PROJECTS[index].title}. Current work is kept.")
        return True

    def receive(self, event):
        if not isinstance(event, dict) or set(event) != {"v", "keys"}:
            return False
        if type(event["v"]) is not int or event["v"] != 1:
            return False
        if type(event["keys"]) is not int or not 0 <= event["keys"] <= 1000:
            return False
        now = self.clock()
        self.last_seen = now
        if self.paused:
            return True
        self.state.keys += event["keys"]
        if event["keys"]:
            self.last_activity = now
        before = self.long_progress
        # Long-term goals use actual presses. Tool upgrades never shorten them.
        self.state.long_progress[self.state.long_goal] = min(self.long_goal.target, before + event["keys"])
        self.state.progress += event["keys"] * self.speed
        while self.state.progress >= self.project.target:
            project = self.project
            self.state.progress -= project.target
            self.state.coins += project.reward
            self.state.shipped += 1
            self.state.completed |= 1 << self.state.project
            following = min(self.state.project + 1, len(PROJECTS) - 1)
            self.state.unlocked = max(self.state.unlocked, following)
            self.state.project = self.state.queued_project if self.state.queued_project >= 0 else following
            self.state.queued_project = -1
            self.shipped_at = now
            self.notice = f"Shipped {project.title}! +{project.reward} coins."
        if before < self.long_goal.target and self.long_progress == self.long_goal.target:
            self.notice = f"Finished {self.long_goal.title}! Choose your next big goal."
        return True

    def tick(self):
        now = self.clock()
        # A machine suspend or slow GUI must not produce hours of offline rewards.
        start = max(self.last_tick, now - 1)
        end = min(now, self.last_activity + 5)
        self.last_tick = now
        dt = max(0, end - start) if not self.paused else 0
        if not dt:
            return
        self.session_seconds += dt
        self.state.active_seconds += dt

    def toggle_pause(self):
        self.tick()
        self.paused = not self.paused
        self.last_activity = -math.inf
        self.notice = "Take your time. No progress is lost." if self.paused else "Ready when you are."

    def upgrade(self):
        if self.state.tools >= 10:
            self.notice = "Your toolkit is fully upgraded."
        elif self.state.coins < self.upgrade_cost:
            self.notice = f"Ship projects to earn {self.upgrade_cost} coins."
        else:
            self.state.coins -= self.upgrade_cost
            self.state.tools += 1
            self.notice = f"Tools upgraded: +{self.speed} work per key."
