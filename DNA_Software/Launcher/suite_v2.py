"""Serve the Suite 2.0 TypeScript preview without replacing the legacy /app host.

Built assets live under apps/web/dist. The preview stays optional: missing
dist files return a clear 503 so the classic launcher path remains usable.
"""

from pathlib import Path
import mimetypes

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "apps" / "web" / "dist"
# Match the legacy /app workspace host: token-bearing preview stays same-origin.
PREVIEW_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; connect-src 'self'; frame-src 'self' blob:; "
    "object-src 'none'; base-uri 'none'; form-action 'none'"
)
BOOTSTRAP = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta http-equiv="Content-Security-Policy" content="__CSP__" />
    <meta name="dna-suite-token" content="__TOKEN__" />
    <title>DNA Workbench</title>
    <script>window.DNA_SUITE_TOKEN = "__TOKEN__";</script>
    <script type="module" src="/v2/assets/main.js"></script>
    <link rel="stylesheet" href="/v2/assets/main.css" />
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>
"""


def available():
    return (DIST / "assets" / "main.js").is_file()


def _safe_asset(relative):
    if not relative or ".." in relative.split("/") or relative.startswith("/"):
        return None
    path = (DIST / relative).resolve()
    try:
        path.relative_to(DIST.resolve())
    except ValueError:
        return None
    if not path.is_file():
        return None
    return path


def serve(handler):
    """Return True when the request was handled as a /v2 preview route."""
    path = handler.path.split("?", 1)[0]
    if path not in ("/v2", "/v2/") and not path.startswith("/v2/"):
        return False
    if path in ("/v2", "/v2/"):
        if not available():
            message = (
                b"Suite 2.0 preview assets are not built. "
                b"Run: bun install --cwd apps/web && bun run --cwd apps/web build\n"
                b"Legacy UI remains at /app.\n"
            )
            handler.send_response(503)
            handler.send_header("Content-Type", "text/plain; charset=utf-8")
            handler.send_header("Content-Length", str(len(message)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(message)
            return True
        document = (
            BOOTSTRAP.replace("__CSP__", PREVIEW_CSP)
            .replace("__TOKEN__", handler.server.token)
            .encode("utf-8")
        )
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(document)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Security-Policy", PREVIEW_CSP)
        handler.end_headers()
        handler.wfile.write(document)
        return True
    relative = path.removeprefix("/v2/")
    asset = _safe_asset(relative)
    if asset is None:
        handler.send_error(404)
        return True
    data = asset.read_bytes()
    content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
    if asset.suffix == ".js":
        content_type = "text/javascript; charset=utf-8"
    elif asset.suffix == ".css":
        content_type = "text/css; charset=utf-8"
    elif asset.suffix == ".map":
        content_type = "application/json; charset=utf-8"
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Security-Policy", PREVIEW_CSP)
    handler.end_headers()
    handler.wfile.write(data)
    return True
