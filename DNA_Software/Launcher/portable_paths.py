"""Location-independent app paths, process-local caches and host WSL identity."""

from functools import lru_cache
from pathlib import Path, PureWindowsPath
import hashlib, json, os

import durable_store

ROOT = Path(__file__).resolve().parents[2]
_ROOTS = {}
INTERNAL = (
    "Profiles",
    "DNA_Software",
    "Projects",
    "DNA_Archiv",
    "References",
    "DNA_Linux",
    "DNAWorkbench_Source",
)


def _path_key(path):
    value = path.replace("\\", "/").rstrip("/")
    return value.casefold() if PureWindowsPath(value).drive else value


def _stored_path(path):
    if not isinstance(path, str) or not path or "\x00" in path:
        return False
    return path.startswith("/") or PureWindowsPath(path).is_absolute()


def _location(path):
    limit = 1024 * 1024
    try:
        with path.open("rb") as stream:
            document = stream.read(limit + 1)
        if len(document) > limit:
            return None
        data = json.loads(document.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not _stored_path(data.get("root")):
        return None
    aliases = data.get("previous_roots", [])
    if not isinstance(aliases, list):
        aliases = []
    return {
        **data,
        "previous_roots": [path for path in aliases if _stored_path(path)],
    }


def configure(root=ROOT):
    root = Path(root).resolve()
    base = root / "DNA_Software/UserData"
    paths = {
        "TEMP": base / "Temp",
        "TMP": base / "Temp",
        "TMPDIR": base / "Temp",
        "XDG_CACHE_HOME": base / "Cache",
        "XDG_DATA_HOME": base / "Data",
        "XDG_CONFIG_HOME": base / "Config",
        "PIP_CACHE_DIR": base / "Cache/pip",
        "UV_CACHE_DIR": base / "Cache/uv",
        "HF_HOME": base / "Cache/huggingface",
        "TORCH_HOME": base / "Cache/torch",
        "MPLCONFIGDIR": base / "Cache/matplotlib",
        "npm_config_cache": base / "Cache/npm",
        "JUPYTER_CONFIG_DIR": base / "Jupyter/config",
        "JUPYTER_DATA_DIR": base / "Jupyter/data",
        "JUPYTER_RUNTIME_DIR": base / "Jupyter/runtime",
        "APPDATA": base / "AppData/Roaming",
        "LOCALAPPDATA": base / "AppData/Local",
    }
    # Keep the catalog readable when portable caches replace LOCALAPPDATA.
    if os.environ.get("LOCALAPPDATA"):
        os.environ.setdefault("DNA_SHARED_LOCALAPPDATA", os.environ["LOCALAPPDATA"])
    for key, path in paths.items():
        path.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(path)
    os.environ["DNA_SUITE_ROOT"] = str(root)
    os.environ["PYTHONNOUSERSITE"] = "1"
    state = base / "Launcher/portable-location.json"
    backup = state.with_suffix(".json.bak")
    with durable_store.lock_for(state):
        current = _location(state)
        saved = current or _location(backup) or {}
        aliases = [*saved.get("previous_roots", [])]
        if saved:
            aliases.append(saved["root"])
        location = str(root)
        previous = {
            _path_key(path): path
            for path in aliases
            if _path_key(path) != _path_key(location)
        }
        value = {**saved, "root": location, "previous_roots": list(previous.values())}
        if current != value:
            durable_store.write(state, value, backup=current is not None)
            _ROOTS.pop(location, None)
            import portable_json

            portable_json.clear_cache()
    return value


def remembered_roots(root=ROOT):
    """Previous install locations, reread only when that record changes."""
    root = Path(root)
    file = root / "DNA_Software/UserData/Launcher/portable-location.json"
    backup = file.with_suffix(".json.bak")

    def stamp(path):
        try:
            info = path.stat()
            ctime_ns = info.st_ctime_ns if os.name == "nt" else 0
            return (info.st_mtime_ns, ctime_ns, info.st_size, info.st_ino)
        except OSError:
            return None

    stamp_pair = (stamp(file), stamp(backup))
    key = str(root)
    cached = _ROOTS.get(key)
    if cached is not None and cached[0] == stamp_pair:
        return cached[1]
    if cached is not None:
        import portable_json

        portable_json.clear_cache()
    location = _location(file) or _location(backup) or {}
    aliases = location.get("previous_roots", [])
    current = _path_key(str(root))
    previous = location.get("root")
    if previous and _path_key(previous) != current and previous not in aliases:
        aliases = [*aliases, previous]
    _ROOTS[key] = (stamp_pair, aliases)
    return aliases


@lru_cache(maxsize=32)
def _reference_targets(settings, _stamp):
    try:
        # Metadata is tiny and does not contain reference or profile contents.
        with settings.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            return ()
        data = json.loads(raw.decode("utf-8-sig"))
        if data.get("schema") != 1 or not isinstance(
            data.get("previous_targets"), list
        ):
            return ()
    except (OSError, ValueError, AttributeError, RecursionError):
        return ()
    target = data.get("target")
    if not isinstance(target, str):
        return ()
    current = PureWindowsPath(target)
    if not current.is_absolute() or not current.drive.endswith(":"):
        return ()
    prefixes = set()
    for value in data["previous_targets"]:
        if not isinstance(value, str) or "\x00" in value:
            continue
        path = PureWindowsPath(value)
        if (
            not path.is_absolute()
            or len(path.parts) < 2
            or not path.drive.endswith(":")
            or path.parts[1:] != current.parts[1:]
        ):
            continue
        prefixes.add(path.as_posix())
        prefixes.add("/mnt/" + path.drive[0].lower() + "/" + "/".join(path.parts[1:]))
    return tuple(sorted(prefixes, key=len, reverse=True))


def rebase(value, root=ROOT, aliases=None):
    root = Path(root)
    if aliases is None:
        aliases = remembered_roots(root)
    current = str(root).replace("\\", "/").rstrip("/")
    current_key = _path_key(current)
    prefixes = previous_references = None

    def convert(s):
        nonlocal prefixes, previous_references
        if not isinstance(s, str):
            return s
        s = __import__("layout_migration").path(s, root)
        normalized = s.replace("\\", "/")
        normalized_key = _path_key(normalized)
        if previous_references is None and _stored_path(normalized):
            settings = root / "DNA_Software/UserData/Launcher/reference-location.json"
            try:
                info = settings.stat(follow_symlinks=False)
                ctime_ns = info.st_ctime_ns if os.name == "nt" else 0
                stamp = (info.st_ino, info.st_size, info.st_mtime_ns, ctime_ns)
                previous_references = (
                    () if settings.is_symlink() else _reference_targets(settings, stamp)
                )
            except OSError:
                previous_references = ()
        for prefix in previous_references or ():
            if normalized_key.startswith(_path_key(prefix) + "/"):
                relative = normalized[len(prefix) + 1 :].split("/")
                if all(
                    part and part not in {".", ".."} and ":" not in part
                    for part in relative
                ):
                    return str(root.joinpath("References", *relative))
        if prefixes is None:
            prefixes = [
                str(old).replace("\\", "/").rstrip("/")
                for old in sorted(aliases, key=len, reverse=True)
            ]
        for prefix in prefixes:
            prefix_key = _path_key(prefix)
            # Moving from a drive root into one of its own subdirectories must
            # not rebase paths that already refer to the new location again.
            if current_key.startswith(prefix_key + "/") and (
                normalized_key == current_key
                or normalized_key.startswith(current_key + "/")
            ):
                return s
            if normalized_key == prefix_key or normalized_key == prefix_key + "/":
                return str(root)
            if normalized_key.startswith(prefix_key + "/"):
                tail = "/".join(normalized.split("/")[len(prefix.split("/")) :])
                if (
                    tail.split("/")[0] == "DNA_Archiv"
                    and not (root / "DNA_Archiv").exists()
                ):
                    return s
                if tail.split("/")[0] in INTERNAL:
                    parts = tail.split("/")
                    if ".." in parts:
                        return s
                    return str(root.joinpath(*parts))
        return s

    def walk(item):
        if isinstance(item, dict):
            return {convert(k): walk(v) for k, v in item.items()}
        if isinstance(item, list):
            return [walk(v) for v in item]
        return convert(item)

    return walk(value)


def registered(root=ROOT):
    result = []
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss"
        ) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                with winreg.OpenKey(key, winreg.EnumKey(key, i)) as child:
                    base = winreg.QueryValueEx(child, "BasePath")[0].removeprefix(
                        "\\\\?\\"
                    )
                    result.append(
                        {
                            "name": winreg.QueryValueEx(child, "DistributionName")[0],
                            "path": base,
                        }
                    )
    except (OSError, ImportError):
        pass
    return result


def distro_name(root=ROOT):
    root = Path(root).resolve()
    expected = root / "DNA_Linux/DNA-SSD"
    for row in registered(root):
        if Path(row["path"]).resolve() == expected:
            return row["name"]
    normalized = str(root).rstrip("/\\").lower()
    return "DNA-WB-" + hashlib.sha256(normalized.encode()).hexdigest()[:12]
