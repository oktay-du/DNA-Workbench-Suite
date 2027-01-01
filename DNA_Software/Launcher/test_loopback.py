"""Direct transport for synthetic service tests. No redirects, proxies or DNS."""

import http.client
import io
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from urllib.parse import urlsplit


def local_request(request, data=None, timeout=10):
    req = (
        request
        if isinstance(request, urllib.request.Request)
        else urllib.request.Request(request, data)
    )
    uri = urlsplit(req.full_url)
    if (
        uri.scheme != "http"
        or not uri.port
        or uri.netloc != f"127.0.0.1:{uri.port}"
        or uri.fragment
    ):
        raise ValueError("Only explicit loopback HTTP endpoints are accepted")
    conn = http.client.HTTPConnection("127.0.0.1", uri.port, timeout=timeout)
    try:
        conn.request(req.get_method(), req.selector, req.data, dict(req.header_items()))
        with conn.getresponse() as response:
            payload = io.BytesIO(response.read())
            if response.status >= 300:
                raise urllib.error.HTTPError(
                    req.full_url,
                    response.status,
                    response.reason,
                    response.headers,
                    payload,
                )
            payload.status = payload.code = response.status
            payload.headers = response.headers
            return payload
    finally:
        conn.close()


class LoopbackTests(unittest.TestCase):
    def test_reject_before_connect(self):
        with patch.object(http.client, "HTTPConnection") as connect:
            for url in (
                "file:///sample",
                "http://example.invalid:80",
                "http://user@127.0.0.1:88",
                "http://127.0.0.1",
            ):
                with self.assertRaises(ValueError):
                    local_request(url)
            connect.assert_not_called()
