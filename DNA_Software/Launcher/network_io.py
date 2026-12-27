"""Separate verified public HTTPS downloads from explicitly local HTTP services."""

import ipaddress
import http.client
import socket
import subprocess
import urllib.parse
import urllib.request
from contextlib import contextmanager

from system_tools import windows_executable


def validate_https(url):
    if not isinstance(url, str) or any(ord(char) < 32 for char in url):
        raise ValueError("Invalid download URL")
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Downloads require public HTTPS without URL credentials")
    public_addresses(parsed.hostname)
    return url


def public_addresses(host):
    results = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(str(item[4][0]) for item in results))
    for text in addresses:
        address = ipaddress.ip_address(text.split("%", 1)[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast or address.is_reserved:
            break
    else:
        if addresses:
            return addresses
    raise ValueError(
        "Public downloads cannot access local or non-public network addresses"
    )


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = public_addresses(self.host)

        def connect_address(
            target,
            timeout=getattr(socket, "_GLOBAL_DEFAULT_TIMEOUT", None),
            source_address=None,
        ):
            error = None
            for address in addresses:
                try:
                    return socket.create_connection(
                        (str(address), int(target[1])), timeout, source_address
                    )
                except OSError as current:
                    error = current
            raise error or OSError("No public address is reachable")

        # Pin TCP to checked IPs; TLS still verifies the original DNS hostname.
        self._create_connection = connect_address
        return super().connect()


class PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(
            PublicHTTPSConnection, req, context=getattr(self, "_context", None)
        )


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class NoLocalRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Local service redirects are not accepted")


def open_https(request, *, timeout=60):
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    validate_https(url)
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), PublicHTTPSHandler(), PublicRedirects()
    ).open(request, timeout=timeout)


@contextmanager
def open_windows_release(url):
    """Use Windows certificate validation for public GitHub release downloads."""
    hosts = {
        "api.github.com",
        "github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
    metadata_request = urllib.parse.urlsplit(url).hostname == "api.github.com"
    for _ in range(6):
        host = urllib.parse.urlsplit(url).hostname
        if host not in hosts:
            raise ValueError("Unexpected release download host")
        validate_https(url)
        addresses = public_addresses(host)
        resolved = ",".join(
            f"[{ip}]" if ":" in str(ip) else str(ip) for ip in addresses
        )
        command = [
            windows_executable("curl.exe"),
            "-q",
            "--globoff",
            "--silent",
            "--show-error",
            "--noproxy",
            "*",
            "--proto",
            "=https",
            "--http1.1",
            "--resolve",
            f"{host}:443:{resolved}",
            "--include",
            "--connect-timeout",
            "25",
            "--max-time",
            "180" if metadata_request else "3600",
            "--speed-limit",
            "1",
            "--speed-time",
            "60",
            "--user-agent",
            "DNAWorkbench-updater",
            "--url",
            url,
        ]
        with subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            try:
                if process.stdout is None or process.stderr is None:
                    raise OSError("No HTTPS response from the release server")
                status = process.stdout.readline(2048).split()
                if len(status) < 2 or not status[0].startswith(b"HTTP/"):
                    error = process.stderr.read(4096).decode("utf-8", "replace").strip()
                    raise OSError(error or "No HTTPS response from the release server")
                headers = http.client.parse_headers(process.stdout)
                if status[1] in {b"301", b"302", b"303", b"307", b"308"}:
                    location = headers.get("Location")
                    if not location:
                        raise ValueError("Release redirect has no destination")
                    url = urllib.parse.urljoin(url, location)
                    continue
                if status[1] != b"200":
                    raise OSError(
                        f"Release server returned HTTP {status[1].decode('ascii')}"
                    )
                yield process.stdout
                if process.wait() != 0:
                    raise OSError("Windows HTTPS release download did not complete")
                return
            finally:
                if process.poll() is None:
                    process.kill()
    raise ValueError("Too many release redirects")


def open_loopback(request, *, timeout=60):
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ("127.0.0.1", "::1")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is None
    ):
        raise ValueError(
            "Local services require literal loopback HTTP with an explicit port"
        )
    # Loopback control traffic must never be routed through an environment proxy.
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoLocalRedirects()
    ).open(request, timeout=timeout)
