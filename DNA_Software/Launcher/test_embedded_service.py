"""Check embedded service readiness and owner-pipe shutdown, without DNA reads."""

from test_loopback import local_request
from contextlib import contextmanager
import json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.error import HTTPError
import public_package


@contextmanager
def isolated_workspace():
    folder = tempfile.mkdtemp()
    try:
        yield folder
    finally:
        # The background Windows hardware probe can still hold its temporary
        # PowerShell policy file just after the Python service has exited.
        deadline = time.monotonic() + 8
        while True:
            try:
                shutil.rmtree(folder)
                break
            except PermissionError as error:
                if (
                    getattr(error, "winerror", None) != 32
                    or time.monotonic() >= deadline
                ):
                    raise
                time.sleep(0.1)


with isolated_workspace() as folder:
    info = Path(folder) / "service.json"
    root = Path(folder) / "isolated suite"
    for source, target in public_package.entries():
        destination = root / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    proc = subprocess.Popen(
        [
            sys.executable,
            str(root / "DNA_Software/Launcher/family.py"),
            "--embedded",
            str(info),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(100):
            if info.exists():
                break
            if proc.poll() is not None:
                raise RuntimeError(proc.stderr.read().decode())
            time.sleep(0.1)
        config = json.loads(info.read_text())
        with local_request(config["url"] + "/visual", timeout=5) as response:
            assert response.status == 200
            assert (
                "<title>DNA · Origin and appearance</title>" in response.read().decode()
            )
        with local_request(config["url"] + "/Locales/de.json", timeout=20) as response:
            assert json.loads(response.read())["Settings"] == "Einstellungen"
        with local_request(
            config["url"] + "/Locales/languages.json", timeout=20
        ) as response:
            assert len(json.loads(response.read())) == 36
        with local_request(
            config["url"] + "/Locales/flags/tr.svg", timeout=20
        ) as response:
            assert response.headers.get_content_type() == "image/svg+xml"
        try:
            local_request(config["url"] + "/Locales/unknown.json", timeout=20)
        except HTTPError as error:
            with error:
                assert error.code == 404
        else:
            raise AssertionError("An unregistered language asset was served")
        proc.stdin.close()
        proc.wait(timeout=8)
        assert proc.returncode == 0
        print(
            "OK: Start signal, internal HTML view, clean stop when closing the EXE connection."
        )
    finally:
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=8)
        finally:
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
