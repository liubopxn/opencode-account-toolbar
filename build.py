"""Build a clean single-file Windows executable with PyInstaller.

The build bundles only toolbar.py — no account data, API keys, cookies,
logs or browser profiles are embedded. On first launch the executable
imports accounts from the local OpenCode configuration, exactly like
running toolbar.py directly.

Usage:
    pip install pyinstaller
    python build.py
"""

from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
NAME = "OpenCodeAccountToolbar"


def main():
    release_dir = ROOT / "release"
    build_dir = ROOT / "build"
    release_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile", "--windowed",
        "--name", NAME,
        "--distpath", str(release_dir),
        "--workpath", str(build_dir / "work"),
        "--specpath", str(build_dir),
        str(ROOT / "toolbar.py"),
    ]
    result = subprocess.run(args)
    if result.returncode:
        print("PyInstaller failed. Make sure it is installed: pip install pyinstaller")
        return result.returncode

    exe = release_dir / f"{NAME}.exe"
    print(f"Built: {exe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
