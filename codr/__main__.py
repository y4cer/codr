import argparse
import fcntl
import json
import os
from pathlib import Path
import sys

from .model import Game, State, state_path


def main():
    parser = argparse.ArgumentParser(description="Little Coder — a local X11 desktop companion")
    parser.add_argument("--demo", action="store_true", help="animate without reading input or saving progress")
    parser.add_argument("--compact", action="store_true", help="small room with goal and progress")
    parser.add_argument("--scale", type=float, help="override window scale (0.5 to 2.0)")
    parser.add_argument("--source", choices=("x11", "nvim"), default="x11")
    parser.add_argument("--state", type=Path, default=state_path(), help="save file")
    parser.add_argument("--socket", type=Path, help="optional Neovim socket path")
    parser.add_argument("--render", type=Path, metavar="PNG", help="render a demo PNG without a display")
    parser.add_argument("--check", action="store_true", help="report available runtime dependencies")
    parser.add_argument("--quit-after", type=float, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.scale is not None and not 0.5 <= args.scale <= 2:
        parser.error("--scale must be between 0.5 and 2.0")
    if args.check:
        import ctypes.util
        import importlib.util
        report = {name: bool(importlib.util.find_spec(name)) for name in ("gi", "cairo")}
        report.update({name: ctypes.util.find_library(name) for name in ("X11", "Xi")})
        report["DISPLAY"] = os.environ.get("DISPLAY")
        print(json.dumps(report, indent=2))
        return 0
    source, lock = None, None
    try:
        if args.demo or args.render:
            state = State(coins=65, shipped=8, tools=1, project=8, unlocked=8,
                          completed=255, progress=760, keys=2048)
        else:
            # One writer per save file, including across X11 / Neovim source modes.
            args.state.parent.mkdir(parents=True, exist_ok=True)
            lock = open(str(args.state) + ".lock", "a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Little Coder is already using this save file") from None
            state = State.load(args.state)
        game = Game(state)
        if args.render:
            from .art import preview
            game.receive({"v": 1, "keys": 0, "saves": 1})
            preview(args.render, game, args.compact, args.scale)
            print(args.render)
            return 0
        if not args.demo:
            if args.source == "x11":
                from .xinput import X11Source
                source = X11Source().start()
            else:
                from .ipc import ActivityServer
                source = ActivityServer(args.socket).start()
            game.receive({"v": 1, "keys": 0, "saves": 0})
        from .app import run
        run(game, source, None if args.demo else args.state,
            args.compact, args.demo, args.source.upper(), args.quit_after, args.scale)
        return 0
    except (RuntimeError, OSError, ValueError, ImportError) as exc:
        print(f"Little Coder: {exc}", file=sys.stderr)
        return 1
    finally:
        if source:
            source.close()
        if lock:
            lock.close()


if __name__ == "__main__":
    sys.exit(main())
