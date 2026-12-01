"""
Cross-platform Nuitka build script for FolderMaster.

Nuitka does not cross-compile: run this script on each target OS (Windows, macOS, Linux)
to get a native build for that OS. The CI workflow in .github/workflows/build.yml does
exactly that on all three.

Usage:
    uv run build.py                    # onefile build (default; .app bundle on macOS)
    uv run build.py --mode standalone  # folder build, faster startup, easier to debug
    uv run build.py --console          # keep a console window for print/traceback output
    uv run build.py --dry-run          # print the Nuitka command without running it
    uv run build.py --clean            # wipe build/ and dist/ first

Output lands in dist/<platform>/.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / "main.py"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"

APP_NAME = "FolderMaster"
COMPANY = "Jovan"
DESCRIPTION = "Organise folders, copy files in bulk and export file inventories"

# Optional icons. The app draws its window icon at runtime, so these only affect the
# executable / bundle icon shown by the OS. Drop the files in and they are picked up.
ICON_DIR = ROOT / "src" / "assets" / "icons"
ICONS = {
    "Windows": ICON_DIR / "app.ico",
    "Darwin": ICON_DIR / "app.icns",
    "Linux": ICON_DIR / "app.png",
}

# Non-Python files the app reads at runtime: (source, destination inside the build).
# Destinations mirror the source tree because main.py resolves them relative to __file__.
DATA_FILES = [
    ("src/assets/styles/default.qss", "src/assets/styles/default.qss"),
    ("src/rules/rules.json", "src/rules/rules.json"),
]

# Packages that are in the repo or pulled in transitively but not needed at runtime.
NO_FOLLOW = [
    "tools",  # legacy standalone tools, not part of the app
    "pytest",
    "IPython",
    "matplotlib",
    "scipy",
]


def read_version() -> str:
    with open(ROOT / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["project"]["version"]


def platform_args(system: str, mode: str, console: bool) -> list[str]:
    icon = ICONS.get(system)
    has_icon = icon is not None and icon.is_file()
    args: list[str] = []

    if system == "Windows":
        args.append(f"--windows-console-mode={'force' if console else 'disable'}")
        if has_icon:
            args.append(f"--windows-icon-from-ico={icon}")

    elif system == "Darwin":
        # A GUI app on macOS should be an .app bundle; onefile inside a bundle adds nothing.
        args += [
            "--macos-create-app-bundle",
            f"--macos-app-name={APP_NAME}",
            f"--macos-app-mode={'gui' if not console else 'ui-element'}",
        ]
        if has_icon:
            args.append(f"--macos-app-icon={icon}")

    elif system == "Linux":
        if has_icon:
            args.append(f"--linux-icon={icon}")

    return args


def build_command(mode: str, console: bool, jobs: int | None) -> list[str]:
    system = platform.system()
    version = read_version()
    out_dir = DIST_DIR / system.lower()

    # macOS always builds an app bundle (standalone); onefile is used elsewhere.
    use_onefile = mode == "onefile" and system != "Darwin"

    cmd = [
        sys.executable, "-m", "nuitka",
        "--onefile" if use_onefile else "--standalone",
        "--enable-plugin=pyside6",
        "--assume-yes-for-downloads",  # lets Nuitka fetch MinGW/dependency tools in CI
        f"--output-dir={out_dir}",
        f"--output-filename={APP_NAME}",
        # Version metadata (used for Windows file properties and the macOS Info.plist).
        f"--product-name={APP_NAME}",
        f"--company-name={COMPANY}",
        f"--file-description={DESCRIPTION}",
        f"--product-version={version}",
        f"--file-version={version}",
        "--remove-output",  # drop the intermediate C build folder when done
    ]

    if use_onefile:
        # Reuse the unpacked files between launches instead of extracting to a new temp dir.
        cmd.append(f"--onefile-tempdir-spec={{CACHE_DIR}}/{COMPANY}/{APP_NAME}/{version}")

    for src, dest in DATA_FILES:
        cmd.append(f"--include-data-files={ROOT / src}={dest}")

    cmd += [f"--nofollow-import-to={pkg}" for pkg in NO_FOLLOW]
    cmd += platform_args(system, mode, console)

    if jobs:
        cmd.append(f"--jobs={jobs}")

    cmd.append(str(ENTRY))
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Build FolderMaster with Nuitka.")
    parser.add_argument("--mode", choices=["onefile", "standalone"], default="onefile",
                        help="onefile = single executable; standalone = folder (default: onefile)")
    parser.add_argument("--console", action="store_true",
                        help="keep a console window (useful for debugging crashes)")
    parser.add_argument("--jobs", type=int, default=os.cpu_count(),
                        help="parallel C compile jobs (default: CPU count)")
    parser.add_argument("--clean", action="store_true", help="delete build/ and dist/ first")
    parser.add_argument("--dry-run", action="store_true", help="print the command and exit")
    args = parser.parse_args()

    for src, _ in DATA_FILES:
        if not (ROOT / src).is_file():
            print(f"error: data file missing: {src}", file=sys.stderr)
            return 1

    cmd = build_command(args.mode, args.console, args.jobs)
    print("Running:\n  " + " \\\n    ".join(cmd), flush=True)
    if args.dry_run:
        return 0

    if args.clean:
        for d in (BUILD_DIR, DIST_DIR):
            shutil.rmtree(d, ignore_errors=True)

    return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
