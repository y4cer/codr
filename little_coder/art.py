"""Original procedural pixel art; the same renderer powers GTK and PNG previews."""

import math
import cairo
from .model import PROJECTS, THEMES

WIDTH, HEIGHT, COMPACT_HEIGHT = 420, 640, 392


def ui_scale(compact=False, override=None):
    return override if override is not None else (5 / 7 if compact else 0.8)


def window_size(compact=False, override=None):
    scale = ui_scale(compact, override)
    return round(WIDTH * scale), round((COMPACT_HEIGHT if compact else HEIGHT) * scale)
BG = "171c24"
PANEL = "202733"
INK = "eee5d5"
MUTED = "9ba8b5"
GOLD = "f1c078"
GREEN = "a7cfad"


def color(ctx, value, alpha=1):
    ctx.set_source_rgba(*(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)), alpha)


def box(ctx, x, y, w, h, fill, radius=0):
    color(ctx, fill)
    if radius:
        r = min(radius, w / 2, h / 2)
        ctx.new_sub_path()
        for cx, cy, a in ((x + w - r, y + r, -math.pi / 2),
                          (x + w - r, y + h - r, 0),
                          (x + r, y + h - r, math.pi / 2),
                          (x + r, y + r, math.pi)):
            ctx.arc(cx, cy, r, a, a + math.pi / 2)
        ctx.close_path()
    else:
        ctx.rectangle(x, y, w, h)
    ctx.fill()


def text(ctx, value, x, y, size=12, fill=INK, bold=False, mono=False):
    ctx.select_font_face("monospace" if mono else "sans-serif", cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    color(ctx, fill)
    ctx.move_to(x, y)
    ctx.show_text(str(value))


def fitted_text(ctx, value, x, y, width, size=12, fill=INK):
    ctx.select_font_face("sans-serif")
    ctx.set_font_size(size)
    while ctx.text_extents(value).x_advance > width and len(value) > 4:
        value = value[:-4] + "..."
    text(ctx, value, x, y, size, fill)


def scene(ctx, x, y, scale, game, t):
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(scale, scale)
    ctx.set_antialias(cairo.ANTIALIAS_NONE)
    theme = game.state.theme
    wall = ("30374b", "2b413f", "443449")[theme]
    lower = ("3b4355", "374d44", "503d50")[theme]
    window = ("182239", "172f34", "292039")[theme]
    r = lambda a, b, w, h, c: box(ctx, a, b, w, h, c)
    r(0, 0, 190, 120, wall)
    r(0, 77, 190, 43, lower)
    r(0, 76, 190, 2, "586071")
    r(0, 105, 190, 15, "282e3a")
    for px in (8, 48, 94, 140, 180):
        r(px, 107, 1, 13, "363c47")
    # Window, moon, stars, rain.
    r(12, 12, 58, 60, "1d2634")
    r(15, 15, 52, 53, "7b8795")
    r(18, 18, 46, 47, window)
    r(48, 24, 9, 9, "f1d6a0")
    r(45, 22, 8, 9, window)
    for sx, sy in ((24, 25), (39, 20), (56, 42), (28, 48), (44, 55)):
        r(sx, sy, 1, 1, "a8b7cc")
    for i in range(7):
        yy = 19 + int((t * 13 + i * 19) % 44)
        r(21 + i * 6, yy, 1, 3, "465974")
    r(39, 17, 3, 49, "7b8795")
    r(17, 40, 48, 3, "7b8795")
    r(10, 68, 62, 4, "bd9b86")
    # Shelves, books, plant.
    r(91, 24, 79, 4, "ae8b77")
    r(94, 28, 3, 4, "6d5f61")
    r(164, 28, 3, 4, "6d5f61")
    for bx, bh, bc in ((98, 13, "c98e85"), (104, 16, "e3b46e"),
                       (110, 12, "96b5ae"), (116, 15, "818eb0")):
        r(bx, 24 - bh, 5, bh, bc)
        r(bx + 1, 22 - bh, 3, 1, "e5dac4")
    r(145, 17, 10, 7, "d18e73")
    r(149, 7, 2, 12, "83ad8d")
    r(143, 9, 6, 4, "a9c49b")
    r(151, 6, 5, 5, "83ad8d")
    # Big floor plant.
    r(24, 87, 16, 16, "c58d78")
    r(22, 86, 20, 4, "e3b297")
    r(31, 65, 2, 22, "749b82")
    for px, py, pw in ((20, 68, 12), (31, 61, 13), (19, 77, 13), (32, 73, 16)):
        r(px, py, pw, 6, "91b694")
        r(px + 2, py - 2, pw - 4, 2, "b0c9a1")
    # Rug and desk.
    r(71, 108, 107, 8, "685967")
    r(76, 110, 97, 3, "8d7180")
    r(85, 90, 94, 5, "d2ad8d")
    r(85, 95, 94, 3, "9f7d70")
    r(89, 98, 4, 14, "78626a")
    r(171, 98, 4, 14, "78626a")
    # Monitor and code.
    r(133, 50, 42, 31, "1c2531")
    r(135, 52, 38, 25, "101b28")
    r(150, 81, 5, 7, "89919c")
    r(144, 87, 18, 2, "abb2b7")
    typing = game.active
    for row, (length, shade) in enumerate(((12, "a7cfad"), (23, "b6a4ce"),
                                          (18, "e0ba7e"), (25, "a7cfad"))):
        offset = 2 if row % 2 else 0
        r(138 + offset, 56 + row * 4, length, 1, shade)
    if int(t * 2) % 2:
        r(154 + int(t * 4) % 10 if typing else 154, 72, 2, 2, "eee5d5")
    if game.state.tools >= 1:
        r(175, 55, 10, 25, "1c2531")
        r(177, 57, 6, 19, "699e9d")
    # Chair and little fox in a hoodie.
    r(97, 80, 16, 25, "252d3b")
    r(100, 103, 18, 4, "202632")
    r(106, 107, 3, 5, "97a0aa")
    r(99, 112, 17, 2, "97a0aa")
    bob = (int(t * 4) % 2) if typing else 0
    r(106, 78 + bob, 19, 17, "98b8b2")
    r(109, 80 + bob, 13, 15, "b1cdc0")
    r(110, 94, 8, 11, "626b8a")
    r(116, 101, 9, 4, "e5d6be")
    # Ears, head, muzzle, eyes.
    r(105, 56 + bob, 6, 12, "db9a70")
    r(120, 56 + bob, 6, 12, "db9a70")
    r(107, 59 + bob, 2, 5, "f2c7a0")
    r(122, 59 + bob, 2, 5, "f2c7a0")
    r(104, 64 + bob, 23, 14, "e6a779")
    r(107, 78 + bob, 17, 3, "e6a779")
    r(112, 73 + bob, 15, 5, "f4d7b1")
    r(125, 71 + bob, 3, 3, "3e353d")
    blinking = int(t * 10) % 47 < 2 or game.paused
    r(119, 68 + bob, 3, 1 if blinking else 3, "3e353d")
    # Headphones.
    r(105, 62 + bob, 17, 2, "44465d")
    r(104, 65 + bob, 4, 10, "69738f")
    r(105, 67 + bob, 2, 6, "a9afbf")
    # Keyboard, hands and coffee.
    r(125, 88, 24, 2, "8995a5")
    for k in range(6):
        r(126 + k * 4, 86, 2, 2, "d5d9d4")
    for i in range(2):
        hand_y = 84 + ((int(t * 8) + i) % 2 if typing else 2)
        r(121 + i * 7, hand_y, 7, 3, "f4d7b1")
    r(160, 83, 7, 7, "e0b47d")
    r(167, 84, 3, 4, "e0b47d")
    r(168, 85, 1, 2, lower)
    for i in range(2):
        sy = 74 + int((t * -3 + i * 5) % 9)
        r(162 + i * 3, sy, 1, 2, "ae9d98")
    # Sleepy loaf cat beside the plant.
    r(53, 99, 17, 7, "bba8a0")
    r(51, 96, 7, 8, "d4c3b0")
    r(51, 93, 2, 4, "d4c3b0")
    r(56, 94, 2, 3, "d4c3b0")
    r(52, 99, 2, 1, "524d57")
    if game.clock() - game.shipped_at < 4:
        for sx, sy in ((95, 48), (128, 40), (177, 37)):
            sy -= int(t * 5) % 7
            r(sx, sy, 5, 1, "f1d084")
            r(sx + 2, sy - 2, 1, 5, "f1d084")
    ctx.restore()


class Renderer:
    def __init__(self):
        self.buttons = {}
        self.hover = None

    def hit(self, x, y):
        for name, (bx, by, bw, bh) in self.buttons.items():
            if bx <= x < bx + bw and by <= y < by + bh:
                return name
        return None

    def button(self, ctx, name, label, x, y, w, h, accent=False):
        self.buttons[name] = (x, y, w, h)
        fill = ("eac591" if self.hover == name else GOLD) if accent else (
            "3b4656" if self.hover == name else "2b3442")
        box(ctx, x, y, w, h, fill, 8)
        text(ctx, label, x + 12, y + h / 2 + 4, 12, BG if accent else INK, bold=accent)

    def progress_bar(self, ctx, x, y, width, progress, target):
        # Whole blocks only. There is deliberately no interpolation or easing.
        blocks, gap = 40, 2
        unit = (width - gap * (blocks - 1)) / blocks
        filled = min(blocks, progress * blocks // target)
        for i in range(blocks):
            box(ctx, x + i * (unit + gap), y, unit, 7,
                GREEN if i < filled else "394151")

    def pomodoro(self, ctx, timer, y):
        s = timer.state
        box(ctx, 20, y, 380, 48, PANEL, 8)
        text(ctx, timer.label, 30, y + 17, 10, GREEN if s.phase != "focus" else GOLD, bold=True)
        cycle = min(s.interval, s.cycle + (s.phase == "focus"))
        text(ctx, f"{cycle}/{s.interval}  {'running' if timer.running else 'ready' if s.remaining == s.duration else 'paused'}",
             30, y + 34, 10, MUTED)
        text(ctx, timer.display_time, 130, y + 30, 21, INK, mono=True, bold=True)
        self.button(ctx, "pomo_toggle", timer.button_label, 218, y + 7, 76, 30, accent=True)
        if s.phase != "focus":
            self.button(ctx, "pomo_skip", ">>", 302, y + 7, 44, 30)
        self.button(ctx, "pomo_settings", "...", 354, y + 7, 36, 30)
        self.progress_bar(ctx, 30, y + 40, 360, s.duration - math.ceil(s.remaining), s.duration)

    def draw(self, ctx, game, t, compact=False, source="X11", demo=False):
        self.buttons = {}
        h = COMPACT_HEIGHT if compact else HEIGHT
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        box(ctx, 0, 0, WIDTH, h, BG, 16)
        p = game.project
        points = f"{game.state.progress:,} / {p.target:,}"
        percent = game.state.progress * 100 // p.target
        status = "PAUSED" if game.paused else "DEMO" if demo else "CONNECTED" if game.connected else "WAITING"
        mood = "taking a breather" if game.paused else "building with you" if game.active else "ready when you are"
        if compact:
            long_view = bool(game.state.long_view)
            goal = game.long_goal if long_view else p
            progress = game.long_progress if long_view else game.state.progress
            count = len(goal.stages)
            step = game.long_stage_index if long_view else game.stage_index
            stage = game.long_stage if long_view else game.stage
            percent = progress * 100 // goal.target
            text(ctx, "little coder", 20, 28, 17, bold=True)
            box(ctx, 167, 19, 6, 6, GREEN if game.connected and not game.paused else GOLD, 2)
            text(ctx, status, 181, 26, 10, MUTED)
            self.button(ctx, "pause", ">" if game.paused else "||", 296, 10, 29, 28)
            self.button(ctx, "compact", "+", 334, 10, 29, 28)
            self.button(ctx, "quit", "x", 371, 10, 29, 28)
            scene(ctx, 58, 43, 1.6, game, t)
            self.pomodoro(ctx, game.pomodoro, 238)
            fitted_text(ctx, goal.title, 20, 309, 280, 17, INK)
            self.button(ctx, "view", "< daily" if long_view else "long >", 315, 290, 85, 25)
            self.progress_bar(ctx, 20, 323, 380, progress, goal.target)
            units = "keys" if long_view else "work"
            fitted_text(ctx, f"{progress:,} / {goal.target:,} {units}", 20, 351, 320, 14, GOLD)
            text(ctx, f"{percent}%", 355, 351, 13, MUTED)
            fitted_text(ctx, f"{step + 1}/{count}  {stage}", 20, 376, 380, 14, MUTED)
            return
        # Header and room.
        box(ctx, 20, 22, 26, 26, GOLD, 7)
        text(ctx, ">_", 24, 40, 12, BG, bold=True, mono=True)
        text(ctx, "little coder", 57, 35, 18, bold=True)
        text(ctx, "a quiet corner for your code", 57, 53, 12, MUTED)
        self.button(ctx, "compact", "-", 334, 22, 29, 28)
        self.button(ctx, "quit", "x", 371, 22, 29, 28)
        box(ctx, 21, 70, 5, 5, GREEN if game.connected and not game.paused else GOLD, 2)
        text(ctx, status, 33, 76, 11, MUTED, mono=True)
        text(ctx, f"{source} / local only", 276, 76, 10, MUTED)
        scene(ctx, 58, 90, 1.6, game, t)
        self.pomodoro(ctx, game.pomodoro, 286)
        text(ctx, mood, 21, 352, 13, GOLD)
        text(ctx, f"{game.state.coins} coins", 310, 352, 12, GOLD)
        box(ctx, 20, 367, 380, 140, PANEL, 10)
        text(ctx, f"GOAL {game.state.project + 1:02d} / {len(PROJECTS)}", 34, 388, 11, MUTED, mono=True)
        text(ctx, f"+{p.reward} coins", 305, 388, 12, GOLD)
        text(ctx, p.title, 34, 412, 21, bold=True)
        fitted_text(ctx, p.pitch, 34, 432, 352, 12, MUTED)
        fitted_text(ctx, f"{game.stage_index + 1}/4  {game.stage}", 34, 453, 352, 14, GREEN)
        self.progress_bar(ctx, 34, 466, 352, game.state.progress, p.target)
        text(ctx, points + " work", 34, 495, 13, GOLD, mono=True)
        text(ctx, f"{percent}%", 342, 495, 12, MUTED, mono=True)
        box(ctx, 20, 516, 380, 60, PANEL, 8)
        self.buttons["long_goals"] = (20, 516, 380, 60)
        text(ctx, game.long_goal.title, 32, 536, 14, bold=True)
        text(ctx, f"{game.long_progress * 100 // game.long_goal.target}%", 350, 536, 12, GOLD)
        fitted_text(ctx, f"LONG TERM  {game.long_progress:,} / {game.long_goal.target:,} keys", 32, 553, 352, 11, MUTED)
        self.progress_bar(ctx, 32, 562, 352, game.long_progress, game.long_goal.target)
        self.button(ctx, "upgrade", "Max tools" if game.state.tools >= 10 else f"Tools / {game.upgrade_cost}",
                    20, 585, 112, 28, accent=True)
        self.button(ctx, "project", "Goals", 140, 585, 67, 28)
        self.button(ctx, "theme", THEMES[game.state.theme], 215, 585, 103, 28)
        self.button(ctx, "pause", "resume" if game.paused else "pause", 326, 585, 74, 28)
        fitted_text(ctx, game.notice, 21, 634, 378, 11, MUTED)


def preview(path, game, compact=False, scale=None):
    width, height = window_size(compact, scale)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * 2, height * 2)
    ctx = cairo.Context(surface)
    ctx.scale(2 * ui_scale(compact, scale), 2 * ui_scale(compact, scale))
    Renderer().draw(ctx, game, 4.2, compact=compact, demo=True)
    surface.write_to_png(str(path))
