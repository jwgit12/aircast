"""Fetch upstream sources for bundled LGPL and MPL libraries for release."""

import hashlib
import importlib.metadata as md
import json
import urllib.request
import zipfile
from pathlib import Path


def sources():
    dest = Path(__file__).resolve().parent / "dist"
    dest.mkdir(exist_ok=True)
    with zipfile.ZipFile(dest / "Library-sources.zip", "w") as archive:
        for name in ("soxr", "zeroconf", "pystray", "certifi"):
            version = md.version(name)
            with urllib.request.urlopen(
                f"https://pypi.org/pypi/{name}/{version}/json", timeout=30
            ) as resp:
                listing = json.load(resp)
            # pystray publishes its Python source in a platform-independent wheel.
            source = next((f for f in listing["urls"] if f["packagetype"] == "sdist"), None)
            if source is None:
                source = next(
                    f for f in listing["urls"] if f["filename"].endswith("none-any.whl")
                )
            if not source["url"].startswith("https://files.pythonhosted.org/"):
                raise ValueError("Unexpected source host")
            with urllib.request.urlopen(source["url"], timeout=60) as resp:
                data = resp.read()
            if hashlib.sha256(data).hexdigest() != source["digests"]["sha256"]:
                raise ValueError("Source distribution digest mismatch")
            print(source["filename"], len(data))
            archive.writestr(Path(source["filename"]).name, data)


if __name__ == "__main__":
    sources()
