"""Build and smoke-test the portable Windows distribution in a clean venv."""

import hashlib
import importlib.metadata as md
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
APP = DIST / "OpenCast"
PACKAGES = [
    line.split("==")[0]
    for line in (ROOT / "requirements.txt").read_text().splitlines()
    if line.strip()
]


def licenses():
    with (APP / "Third-party notices.txt").open("w", encoding="utf8") as out:
        print(
            "OpenCast uses third-party components under their respective licenses.\nThe following includes runtime and build dependencies.\n",
            file=out,
        )

        def include(name, path):
            print("\n" + name + "\n" + "-" * 68 + "\n", file=out)
            print(path.read_text(encoding="utf8", errors="replace"), file=out)

        include("Python " + sys.version, Path(sys.base_prefix) / "LICENSE.txt")
        include("Tcl/Tk", Path(sys.base_prefix) / "tcl/tk8.6/license.terms")
        for package in PACKAGES:
            dist = md.distribution(package)
            print(
                f"\n{dist.name} {dist.version}  https://pypi.org/project/{dist.name}/{dist.version}/",
                file=out,
            )
            for path in dist.files or []:
                if ".dist-info/" in str(path) and path.name.lower().startswith(
                    ("license", "copying", "notice")
                ):
                    include(f"{dist.name} / {path.name}", Path(dist.locate_file(path)))


def build():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
        raise SystemExit("Build with 64-bit Python 3.13 on Windows.")
    os.chdir(ROOT)
    subprocess.run([sys.executable, "-m", "unittest", "-v"], check=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onedir",
            "--windowed",
            "--name",
            "OpenCast",
            "--icon",
            "opencast.ico",
            "--add-data",
            "opencast.ico;.",
            "--add-data",
            "speaker.png;.",
            "--hidden-import",
            "pystray._win32",
            "--exclude-module",
            "PIL.ImageQt",
            "--exclude-module",
            "numpy.testing",
            "opencast.py",
        ],
        check=True,
    )
    licenses()
    for doc in ("LICENSE", "README.md", "CONTRIBUTING.md", "requirements.txt"):
        shutil.copyfile(ROOT / doc, APP / doc)
    (APP / "docs").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "docs/opencast.png", APP / "docs/opencast.png")
    subprocess.run([APP / "OpenCast.exe", "--smoke-test"], timeout=60, check=True)
    archive = DIST / "OpenCast-Windows-x64.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted(APP.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(DIST))
    print(archive.name, hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
