"""Original procedural pixel art; the same renderer powers GTK and PNG previews."""

import math
import cairo
from .model import PROJECTS, THEMES
from .design import palette

WIDTH, HEIGHT, COMPACT_HEIGHT = 420, 640, 392


def ui_scale(compact=False, override=None):
    return override if override is not None else (5 / 7 if compact else 0.8)


def window_size(compact=False, override=None):
    scale = ui_scale(compact, override)
    return round(WIDTH * scale), round((COMPACT_HEIGHT if compact else HEIGHT) * scale)
INK = palette(0).text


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
    ctx.select_font_face("monospace" if mono else "Cantarell", cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    color(ctx, fill)
    ctx.move_to(x, y)
    ctx.show_text(str(value))


def fitted_text(ctx, value, x, y, width, size=12, fill=INK, bold=False):
    ctx.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    while ctx.text_extents(value).x_advance > width and len(value) > 4:
        value = value[:-4] + "..."
    text(ctx, value, x, y, size, fill, bold=bold)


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
        self.tooltips = {}
        self.hover = None
        self.colors = palette(0)

    def hit(self, x, y):
        for name, (bx, by, bw, bh) in self.buttons.items():
            if bx <= x < bx + bw and by <= y < by + bh:
                return name
        return None

    def icon(self, ctx, name, x, y, fill):
        """One 16px, 1.8px-stroke family; no font-dependent symbol glyphs."""
        ctx.save()
        ctx.translate(x, y)
        color(ctx, fill)
        ctx.set_line_width(1.8)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        if name == "close":
            for points in ((3, 3, 13, 13), (13, 3, 3, 13)):
                ctx.move_to(*points[:2]); ctx.line_to(*points[2:])
        elif name == "pause":
            for xx in (5, 11):
                ctx.move_to(xx, 3); ctx.line_to(xx, 13)
        elif name == "play":
            ctx.move_to(4, 2); ctx.line_to(13, 8); ctx.line_to(4, 14); ctx.close_path()
        elif name == "collapse":
            ctx.move_to(3, 8); ctx.line_to(13, 8)
        elif name == "expand":
            for points in ((2, 6, 2, 2, 6, 2), (10, 14, 14, 14, 14, 10)):
                ctx.move_to(*points[:2]); ctx.line_to(*points[2:4]); ctx.line_to(*points[4:])
        elif name == "skip":
            for xx in (2, 8):
                ctx.move_to(xx, 3); ctx.line_to(xx+5, 8); ctx.line_to(xx, 13)
        elif name == "settings":
            for yy, xx in ((4, 5), (11, 11)):
                ctx.move_to(1, yy); ctx.line_to(xx-2, yy)
                ctx.move_to(xx+2, yy); ctx.line_to(15, yy)
                ctx.move_to(xx+2, yy); ctx.arc(xx, yy, 2, 0, math.tau)
        elif name in ("sound", "muted"):
            ctx.move_to(1, 6); ctx.line_to(4, 6); ctx.line_to(8, 3)
            ctx.line_to(8, 13); ctx.line_to(4, 10); ctx.line_to(1, 10); ctx.close_path()
            if name == "sound":
                ctx.move_to(11, 5); ctx.curve_to(14, 6, 14, 10, 11, 11)
            else:
                ctx.move_to(11, 6); ctx.line_to(15, 10)
                ctx.move_to(15, 6); ctx.line_to(11, 10)
        ctx.stroke()
        ctx.restore()

    def button(self, ctx, name, label, x, y, w, h, accent=False, icon=None, hint=None):
        self.buttons[name] = (x, y, w, h)
        self.tooltips[name] = hint or label
        p = self.colors
        fill = (p.text if self.hover == name else p.accent) if accent else (
            p.hover if self.hover == name else p.control)
        box(ctx, x, y, w, h, fill, 7)
        ink = p.background if accent else p.text
        if icon:
            self.icon(ctx, icon, x+(w-16)/2, y+(h-16)/2, ink)
        else:
            ctx.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            ctx.set_font_size(15)
            ext = ctx.text_extents(label)
            text(ctx, label, x+(w-ext.width)/2-ext.x_bearing,
                 y+(h-ext.height)/2-ext.y_bearing, 15, ink, bold=True)

    def progress_bar(self, ctx, x, y, width, progress, target, height=6, fill=None):
        # Whole blocks only. Never tween or animate numeric progress.
        blocks, gap = 40, 2
        unit = (width - gap * (blocks - 1)) / blocks
        filled = min(blocks, progress * blocks // target)
        for i in range(blocks):
            box(ctx, x+i*(unit+gap), y, unit, height,
                (fill or self.colors.success) if i < filled else self.colors.track, 1)

    def room(self, ctx, game, t, compact):
        x, y, scale = (67.5, 48, 1.5) if compact else (20, 68, 2)
        # Pixel art is the illustration; UI colors/typography are kept separate.
        scene(ctx, x, y, scale, game, t)

    def pomodoro(self, ctx, timer, y, compact=False):
        s, p = timer.state, self.colors
        height = 64 if compact else 88
        box(ctx, 20, y, 380, height, p.surface, 10)
        accent = p.accent if s.phase == "focus" else p.success
        cycle = min(s.interval, s.cycle + (s.phase == "focus"))
        text(ctx, timer.label, 32, y+19, 12, accent, bold=True)
        text(ctx, f"{cycle}/{s.interval}", 164, y+19, 12, p.muted, mono=True)
        text(ctx, timer.display_time, 32, y+(49 if compact else 62),
             28 if compact else 36, p.text, mono=True, bold=True)
        state = "Running" if timer.running else "Ready" if s.remaining == s.duration else "Paused"
        if compact:
            text(ctx, state, 145, y+47, 12, p.muted)
            self.button(ctx, "pomo_toggle", timer.button_label, 214, y+17, 88, 36, accent=True,
                        hint=f"{timer.button_label} Pomodoro timer")
            if s.phase != "focus":
                self.button(ctx, "pomo_skip", "", 310, y+17, 36, 36, icon="skip", hint="Skip this break")
            self.button(ctx, "pomo_settings", "", 354, y+17, 36, 36, icon="settings", hint="Pomodoro settings and statistics")
        else:
            text(ctx, state, 210, y+19, 12, p.muted)
            self.button(ctx, "pomo_toggle", timer.button_label, 238, y+32, 104, 38, accent=True,
                        hint=f"{timer.button_label} Pomodoro timer")
            self.button(ctx, "pomo_settings", "", 354, y+8, 36, 32, icon="settings", hint="Pomodoro settings and statistics")
            if s.phase != "focus":
                self.button(ctx, "pomo_skip", "", 354, y+44, 36, 32, icon="skip", hint="Skip this break")
        self.progress_bar(ctx, 32, y+height-8, 356, s.duration-math.ceil(s.remaining), s.duration, 3, accent)

    def draw(self, ctx, game, t, compact=False, demo=False, error=None,
             sound_enabled=False, sound_label="Soft tone", sound_error=None):
        self.buttons, self.tooltips = {}, {}
        self.colors = p = palette(game.state.theme)
        h = COMPACT_HEIGHT if compact else HEIGHT
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        box(ctx, 0, 0, WIDTH, h, p.background, 18)
        # Brand and window actions stay at the same top-right anchor in both views.
        color(ctx, p.success if game.active else p.accent)
        ctx.arc(24, 28, 3, 0, math.tau); ctx.fill()
        text(ctx, "little coder", 36, 34, 20, p.text, bold=True)
        self.button(ctx, "sound", "", 232, 10, 36, 36,
                    icon="sound" if sound_enabled else "muted",
                    hint=sound_error or f"Sound {'on' if sound_enabled else 'off'} · {sound_label}\nClick: settings · Middle click: sound on/off")
        if sound_enabled or sound_error:
            color(ctx, p.accent if sound_error else p.success)
            ctx.arc(263, 14, 3, 0, math.tau); ctx.fill()
        if compact:
            self.button(ctx, "pause", "", 276, 10, 36, 36,
                        icon="play" if game.paused else "pause", hint="Resume key counting" if game.paused else "Pause key counting")
        self.button(ctx, "compact", "", 320, 10, 36, 36,
                    icon="expand" if compact else "collapse", hint="Expand window" if compact else "Compact window")
        self.button(ctx, "quit", "", 364, 10, 36, 36, icon="close", hint="Save and quit")
        self.room(ctx, game, t, compact)
        if compact and error:
            box(ctx, 20, 48, 380, 30, p.surface, 6)
            fitted_text(ctx, error, 28, 68, 364, 14, p.accent)
        self.pomodoro(ctx, game.pomodoro, 236 if compact else 316, compact)
        if compact:
            long_view = bool(game.state.long_view)
            goal = game.long_goal if long_view else game.project
            progress = game.long_progress if long_view else game.state.progress
            step = game.long_stage_index if long_view else game.stage_index
            stage = game.long_stage if long_view else game.stage
            fitted_text(ctx, goal.title, 20, 330, 276, 19, p.text, bold=True)
            self.button(ctx, "view", "Daily" if long_view else "Long term", 308, 308, 92, 32,
                        hint="Show small project" if long_view else "Show long-term goal")
            self.progress_bar(ctx, 20, 344, 380, progress, goal.target)
            units = "keys" if long_view else "work"
            fitted_text(ctx, f"{progress:,} / {goal.target:,} {units}", 20, 367, 322, 16, p.success)
            text(ctx, f"{progress*100//goal.target}%", 355, 367, 14, p.muted, mono=True)
            fitted_text(ctx, f"{step+1}/{len(goal.stages)}  {stage}", 20, 385, 380, 14, p.muted)
            return
        # Quiet status line; technical source information belongs in diagnostics.
        fitted_text(ctx, error or ("Demo · sample progress" if demo else game.notice),
                    20, 55, 380, 13, p.muted)
        goal = game.project
        text(ctx, "ON YOUR DESK", 20, 432, 12, p.muted, bold=True)
        fitted_text(ctx, f"{game.state.coins:,} coins", 296, 432, 104, 12, p.accent)
        fitted_text(ctx, goal.title, 20, 458, 380, 23, p.text, bold=True)
        fitted_text(ctx, f"{game.stage_index+1}/4  {game.stage}", 20, 481, 380, 15, p.muted)
        self.progress_bar(ctx, 20, 491, 380, game.state.progress, goal.target)
        text(ctx, f"{game.state.progress:,} / {goal.target:,} work", 20, 518, 15, p.success, mono=True)
        text(ctx, f"{game.state.progress*100//goal.target}%", 355, 518, 14, p.muted, mono=True)
        # Long goal is an operable row, visually quieter than the current project.
        box(ctx, 20, 531, 380, 1, p.line)
        if self.hover == "long_goals":
            box(ctx, 16, 535, 388, 52, p.surface, 7)
        self.buttons["long_goals"] = (20, 535, 380, 52)
        self.tooltips["long_goals"] = "Choose a long-term goal"
        fitted_text(ctx, game.long_goal.title, 20, 553, 294, 17, p.text, bold=True)
        text(ctx, f"{game.long_progress*100//game.long_goal.target}%", 355, 553, 14, p.success, mono=True)
        fitted_text(ctx, f"LONG TERM  {game.long_progress:,} / {game.long_goal.target:,} keys", 20, 575, 380, 13, p.muted)
        self.progress_bar(ctx, 20, 583, 380, game.long_progress, game.long_goal.target, 3)
        self.button(ctx, "upgrade", "Tools max" if game.state.tools >= 10 else f"Tools · {game.upgrade_cost}",
                    20, 600, 112, 32, hint=f"Upgrade tools · you have {game.state.coins} coins")
        self.button(ctx, "project", "Goals", 140, 600, 72, 32, hint="Browse all 24 small projects")
        self.button(ctx, "theme", THEMES[game.state.theme].title(), 220, 600, 100, 32, hint="Change room and interface colors")
        self.button(ctx, "pause", "Resume" if game.paused else "Pause", 328, 600, 72, 32,
                    hint="Resume key counting" if game.paused else "Pause key counting")


def preview(path, game, compact=False, scale=None):
    width, height = window_size(compact, scale)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * 2, height * 2)
    ctx = cairo.Context(surface)
    ctx.scale(2 * ui_scale(compact, scale), 2 * ui_scale(compact, scale))
    Renderer().draw(ctx, game, 4.2, compact=compact, demo=True)
    surface.write_to_png(str(path))
