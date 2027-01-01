"""Build Pillow's current security code for DeepVariant's pinned Python 3.10.

This changes packaging compatibility only; no native decoder fix is reverted.
The resulting wheel is built on the user's computer, never redistributed here.
"""

import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import tempfile
import http.client
from urllib.parse import urlsplit

URL = "https://files.pythonhosted.org/packages/ce/a4/9cc30690a394a8305e8be4c9036aa16d0dfddadd09079860b582f562496d/pillow-13.0.0.tar.gz"
SHA256 = "cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510"


def build(destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dna-pillow-build-") as temporary:
        temporary = Path(temporary)
        archive = temporary / "pillow.tar.gz"
        source_url = urlsplit(URL)
        if (
            source_url.scheme != "https"
            or source_url.netloc != "files.pythonhosted.org"
            or not source_url.path.startswith("/packages/")
        ):
            raise ValueError("Unexpected package origin")
        client = http.client.HTTPSConnection("files.pythonhosted.org", timeout=60)
        try:
            client.request("GET", source_url.path)
            with client.getresponse() as response:
                if response.status != 200:
                    raise ValueError("Unexpected package response")
                data = response.read(64 * 1024**2 + 1)
        finally:
            client.close()
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("Pillow source archive checksum mismatch")
        archive.write_bytes(data)
        with tarfile.open(archive) as source:
            for entry in source.getmembers():
                path = PurePosixPath(entry.name)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or not (entry.isfile() or entry.isdir())
                ):
                    raise ValueError("Unsupported Pillow source archive entry")
            for entry in source.getmembers():
                target = temporary / entry.name
                if not target.resolve().is_relative_to(temporary.resolve()):
                    raise ValueError("Pillow source path escapes its build directory")
                if entry.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with (
                        source.extractfile(entry) as stream,
                        target.open("xb") as output,
                    ):
                        shutil.copyfileobj(stream, output)
        root = temporary / "pillow-13.0.0"
        project = root / "pyproject.toml"
        text = project.read_text(encoding="utf-8")
        if text.count('requires-python = ">=3.11"') != 1:
            raise ValueError("Pillow packaging compatibility rule changed")
        project.write_text(
            text.replace('requires-python = ">=3.11"', 'requires-python = ">=3.10"'),
            encoding="utf-8",
        )
        version = root / "src/PIL/_version.py"
        text = version.read_text(encoding="utf-8")
        if text.count("13.0.0") != 1:
            raise ValueError("Pillow source version changed")
        version.write_text(
            text.replace("13.0.0", "13.0.0+dnacp310.1"), encoding="utf-8"
        )
        environment = dict(os.environ, MAX_CONCURRENCY="2")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                "--wheel-dir",
                str(destination),
                str(root),
            ],
            check=True,
            env=environment,
            timeout=900,
        )


if __name__ == "__main__":
    build(sys.argv[1])
