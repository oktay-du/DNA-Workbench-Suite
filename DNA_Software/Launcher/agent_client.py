"""Connect to the existing local suite, without proxies, redirects or tokens in output."""

from pathlib import Path
import http.client, os, urllib.parse
import portable_json as json

ROOT = Path(__file__).resolve().parents[2]
MAX_CONTROL_BYTES = 16 * 1024
MAX_REQUEST_BYTES = 8 * 1024 * 1024
MAX_RESPONSE_BYTES = 16 * 1024 * 1024


def request_frames(stream, limit=MAX_REQUEST_BYTES):
    """Yield bounded JSON lines. An oversized frame is drained before the next request."""
    while line := stream.readline(limit + 1):
        if len(line) <= limit:
            yield line
            continue
        newline = "\n" if isinstance(line, str) else b"\n"
        while line and not line.endswith(newline):
            line = stream.readline(65536)
        yield None


def control_path(path):
    return Path(path) if path else ROOT / "DNA_Software/UserData/Launcher/control.json"


class ClientError(RuntimeError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class Client:
    def __init__(self, path=None, timeout=180):
        self.path = control_path(path)
        self.timeout = timeout
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(MAX_CONTROL_BYTES + 1)
        except OSError as error:
            raise ClientError(
                "APP_NOT_RUNNING", "Start DNA_Launcher.exe or run DNA.cmd serve first."
            ) from error
        try:
            if len(raw) > MAX_CONTROL_BYTES:
                raise ValueError("Local session metadata is too large")
            self.config = json.loads(raw.decode("utf-8"))
            if not isinstance(self.config, dict) or not isinstance(
                self.config.get("url"), str
            ):
                raise ValueError("Expected local session metadata")
            url = urllib.parse.urlsplit(self.config["url"])
        except (ValueError, RecursionError) as error:
            raise ClientError(
                "INVALID_CONTROL_FILE", "Invalid local session metadata"
            ) from error
        if (
            url.scheme != "http"
            or url.hostname != "127.0.0.1"
            or url.username
            or url.password
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            raise ClientError(
                "INVALID_CONTROL_FILE",
                "Control endpoint must be an unredirected loopback HTTP address.",
            )
        try:
            self.port = url.port
        except ValueError:
            raise ClientError("INVALID_CONTROL_FILE", "Invalid port")
        token = self.config.get("token")
        instance = self.config.get("instance")
        if (
            not self.port
            or not isinstance(token, str)
            or not 1 <= len(token) <= 256
            or not token.isascii()
            or not token.isprintable()
            or not isinstance(instance, str)
            or not instance
        ):
            raise ClientError("INVALID_CONTROL_FILE", "Invalid local session metadata")
        info = self.post("/agent/ping", {})
        if info.get("instance") != self.config.get("instance"):
            raise ClientError(
                "STALE_SESSION", "The control file belongs to an older app instance."
            )

    def post(self, path, value):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=self.timeout
        )
        try:
            body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode(
                "utf-8"
            )
            connection.request(
                "POST",
                path,
                body,
                {
                    "Content-Type": "application/json",
                    "X-DNA-Token": self.config["token"],
                },
            )
            response = connection.getresponse()
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ClientError(
                    "RESPONSE_TOO_LARGE", "Local response exceeded 16 MiB"
                )
            if 300 <= response.status < 400:
                raise ClientError(
                    "REDIRECT_REFUSED", "Local control never follows redirects"
                )
            try:
                result = json.loads(raw.decode("utf-8"))
                if not isinstance(result, dict):
                    raise ValueError("Expected a JSON response object")
            except (ValueError, RecursionError) as error:
                if response.status != 200:
                    raise ClientError(
                        "COMMAND_FAILED",
                        f"Local request failed (HTTP {response.status}).",
                    ) from error
                raise ClientError(
                    "INVALID_RESPONSE", "Invalid local workspace response."
                ) from error
            if (
                response.status != 200
                or result.get("ok") is False
                or result.get("error")
            ):
                raise ClientError(
                    result.get("code", "COMMAND_FAILED"),
                    str(result.get("error", response.reason)),
                )
            return result
        except (OSError, http.client.HTTPException) as error:
            raise ClientError(
                "APP_NOT_RUNNING", "Local suite is unavailable; restart the app."
            ) from error
        finally:
            connection.close()

    def call(self, command, arguments=None, request_id=None):
        payload = {"command": command, "arguments": arguments or {}}
        if request_id:
            payload["request_id"] = request_id
        return self.post("/agent/execute", payload)


class SessionClient:
    """Reuse a verified client for stdio and reconnect when the host rewrites its control file."""

    def __init__(self, path=None):
        self.path = control_path(path)
        self._client = None
        self._stamp = None

    def call(self, command, arguments=None, request_id=None):
        try:
            state = self.path.stat()
            stamp = (
                state.st_dev,
                state.st_ino,
                state.st_size,
                state.st_mtime_ns,
                state.st_ctime_ns if os.name == "nt" else 0,
            )
        except OSError:
            stamp = None
        if self._client is None or stamp is None or stamp != self._stamp:
            self._client = None
            self._client = Client(self.path)
            self._stamp = stamp
        try:
            return self._client.call(command, arguments, request_id)
        except ClientError as error:
            if error.code == "APP_NOT_RUNNING":
                self._client = None
            raise
