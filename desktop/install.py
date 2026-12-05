#!/usr/bin/env python3
"""Install the launcher and icon for the current user; no root or downloads."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess


def desktop_string(value):
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def exec_argument(path):
    # Exec uses its own quoting, followed by desktop-entry string unescaping.
    value = str(path).replace("%", "%%")
    for char in ("\\", '"', "`", "$"):
        value = value.replace(char, "\\" + char)
    return desktop_string('"' + value + '"')


def main():
    parser = argparse.ArgumentParser(description="Install Little Coder in the application menu")
    parser.add_argument("--data-home", type=Path, default=Path(
        os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    launcher = root / "run.sh"
    if not os.access(launcher, os.X_OK):
        raise SystemExit(f"Launcher is not executable: {launcher}")
    command = Path.home() / ".local/bin/codr"
    command.parent.mkdir(parents=True, exist_ok=True)
    try:
        command.symlink_to(launcher)
    except FileExistsError:
        if not command.is_symlink() or command.readlink() != launcher:
            raise SystemExit(f"Command path already in use: {command}") from None
    applications = args.data_home.expanduser().resolve() / "applications"
    icons = applications.parent / "icons/hicolor/scalable/apps"
    applications.mkdir(parents=True, exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    entry = applications / "little-coder.desktop"
    content = (root / "desktop/little-coder.desktop.in").read_text()
    content = content.replace("@EXEC@", exec_argument(launcher))
    content = content.replace("@TRYEXEC@", desktop_string(launcher))
    entry.write_text(content)
    entry.chmod(0o644)
    shutil.copyfile(root / "desktop/little-coder.svg", icons / "little-coder.svg")
    icon_updater = shutil.which("gtk-update-icon-cache")
    if icon_updater:
        subprocess.run([icon_updater, "--force", "--ignore-theme-index",
                        str(icons.parent.parent)], check=True)
    validator = shutil.which("desktop-file-validate")
    if validator:
        subprocess.run([validator, str(entry)], check=True)
    updater = shutil.which("update-desktop-database")
    if updater:
        subprocess.run([updater, str(applications)], check=True)
    print(f"Command: {command}")
    print(f"Installed: {entry}")
    print(f"Icon: {icons / 'little-coder.svg'}")
    print("Find Little Coder in the application menu and add it to Favorites.")


if __name__ == "__main__":
    main()
