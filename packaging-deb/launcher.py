#!/usr/bin/python3 -I
"""Use the installed payload. No elevated setup or system service at first launch."""

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.umask(0o077)
args = sys.argv[1:] or ["commands"]
data = Path(__file__).resolve().parents[1] / "lib" / "dna-workbench"

# The application deliberately resolves its writable workspace relative to
# dna_cli.py. Stage only the public manifest payload under the current account.
# On upgrades never erase projects, profiles, credentials or user-created files.
import fcntl
import hashlib
import json
import runpy
import shutil
import tempfile

base = Path.home() / ".local/share/dna-workbench"
base.mkdir(mode=0o700, parents=True, exist_ok=True)
if base.is_symlink() or base.stat().st_uid != os.getuid():
    raise SystemExit("Use a private directory owned by the current account.")
with (base / ".package-lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    stamp = base / ".package-files.json"
    old = json.loads(stamp.read_text()) if stamp.is_file() else {}
    new = {}
    for src in data.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(data).as_posix()
        dest = base / rel
        if dest.resolve() != dest:
            raise SystemExit("Unexpected path redirection: " + rel)
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        new[rel] = digest
        if dest.exists():
            actual = hashlib.sha256(dest.read_bytes()).hexdigest()
            if actual == digest:
                continue
            if actual != old.get(rel):
                raise SystemExit(
                    "Preserve your edited package file before updating: " + rel
                )
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
            with src.open("rb") as f:
                shutil.copyfileobj(f, stream)
        Path(stream.name).replace(dest)
    if old != new:
        with tempfile.NamedTemporaryFile(dir=base, delete=False) as tmp:
            tmp.write(json.dumps(new, sort_keys=True).encode())
        Path(tmp.name).replace(stamp)
entry = base / "DNA_Software/Launcher/dna_cli.py"
sys.path.insert(0, str(entry.parent))
sys.argv = [str(entry), *args]
runpy.run_path(str(entry), run_name="__main__")
