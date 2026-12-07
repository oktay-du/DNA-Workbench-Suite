"""Native desktop window for the same loopback workspace the Windows EXE hosts.

The window is the desktop owner. It does not open the system browser.
"""

from pathlib import Path
from contextlib import suppress
import json, subprocess, sys, tempfile, time, urllib.parse, threading, collections


def embedded_command(info_path, python=None):
    launcher = Path(__file__).resolve().with_name("family.py")
    return [python or sys.executable, str(launcher), "--embedded", str(info_path)]


def workspace_url(service_url):
    parsed = urllib.parse.urlsplit(str(service_url))
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.port is None
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("The desktop window only opens the loopback workspace")
    return "http://127.0.0.1:%d/app" % parsed.port


def wait_for_service(info_path, process, timeout=20):
    info_path = Path(info_path)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if info_path.is_file():
            return json.loads(info_path.read_text(encoding="utf-8"))
        if process.poll() is not None:
            detail = ""
            tail = getattr(process, "_dna_stderr_tail", None)
            if isinstance(tail, collections.deque):
                process._dna_stderr_thread.join(1)
                detail = b"".join(tail).decode(errors="replace").strip()
            elif process.stderr is not None:
                detail = process.stderr.read().decode(errors="replace").strip()
            raise RuntimeError(
                detail or "The local workspace service stopped before it was ready"
            )
        time.sleep(0.05)
    raise TimeoutError("The local workspace service did not respond")


def allowed_workspace_uri(candidate, origin):
    if candidate in ("about:blank", "about:srcdoc"):
        return True
    parsed = urllib.parse.urlsplit(candidate)
    expected = urllib.parse.urlsplit(workspace_url(origin))
    return (
        parsed.scheme == expected.scheme
        and parsed.hostname == expected.hostname
        and parsed.port == expected.port
        and not parsed.username
        and not parsed.password
    )


def content_filter_rules(origin):
    local = urllib.parse.urlsplit(workspace_url(origin))
    return [
        {
            "trigger": {"url-filter": "^(https?|wss?|file|ftp):"},
            "action": {"type": "block"},
        },
        {
            "trigger": {
                "url-filter": "^http://127[.]0[.]0[.]1:" + str(local.port) + "/"
            },
            "action": {"type": "ignore-previous-rules"},
        },
    ]


def drain_service_stderr(process):
    tail = collections.deque(maxlen=32)
    process._dna_stderr_tail = tail

    def read():
        try:
            while block := process.stderr.read1(4096):
                tail.append(block)
        except (OSError, ValueError):
            pass

    thread = threading.Thread(target=read, daemon=True)
    process._dna_stderr_thread = thread
    thread.start()
    return thread


def install_webkit_filter(web, url, WebKit2, GLib, directory):
    store = WebKit2.UserContentFilterStore.new(str(directory))
    loop = GLib.MainLoop()
    result = []

    def saved(store, task, _data):
        try:
            result.append(store.save_finish(task))
        except Exception as error:
            result.append(error)
        loop.quit()

    rules = GLib.Bytes.new(json.dumps(content_filter_rules(url)).encode("utf-8"))
    store.save("dna-loopback", rules, None, saved, None)
    loop.run()
    if not result or isinstance(result[0], Exception):
        raise RuntimeError(
            "The desktop network isolation filter could not be installed"
        )
    web.get_user_content_manager().add_filter(result[0])


def open_webkit(url):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gtk, WebKit2, GLib

    window = Gtk.Window(title="DNA Workbench")
    window.set_default_size(1280, 800)
    web = WebKit2.WebView()
    web.get_settings().set_enable_javascript(True)
    web.get_settings().set_javascript_can_open_windows_automatically(False)

    def policy(_web, decision, kind):
        if kind in (
            WebKit2.PolicyDecisionType.NAVIGATION_ACTION,
            WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION,
        ):
            candidate = decision.get_request().get_uri()
            if not allowed_workspace_uri(candidate, url):
                decision.ignore()
                return True
        return False

    web.connect("decide-policy", policy)
    with tempfile.TemporaryDirectory(prefix="dna-webkit-filter-") as filter_directory:
        install_webkit_filter(web, url, WebKit2, GLib, filter_directory)
        web.load_uri(url)
        window.add(web)
        window.connect("destroy", Gtk.main_quit)
        window.show_all()
        Gtk.main()


def open_macos(url):
    root = Path(__file__).resolve().parents[2]
    viewer = root / "DNA-Workbench.app/Contents/MacOS/DNAWorkbenchWebView"
    if not viewer.is_file():
        raise FileNotFoundError(
            "Build or extract the macOS application alongside the workspace."
        )
    subprocess.run([str(viewer), url], check=True)


def _stop_service(process):
    if process.stdin is not None:
        with suppress(OSError, ValueError):
            process.stdin.close()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                process.kill()
            process.wait(timeout=5)


def run():
    with tempfile.TemporaryDirectory(prefix="dna-desktop-") as directory:
        info_path = Path(directory) / "service.json"
        process = subprocess.Popen(
            embedded_command(info_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        stderr_thread = None
        try:
            stderr_thread = drain_service_stderr(process)
            service = wait_for_service(info_path, process)
            url = workspace_url(service["url"])
            if sys.platform == "darwin":
                open_macos(url)
            else:
                open_webkit(url)
        finally:
            try:
                _stop_service(process)
            finally:
                if stderr_thread is not None:
                    stderr_thread.join(2)
                if process.stderr is not None:
                    process.stderr.close()


def main(argv=None):
    del argv
    try:
        run()
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
