import io
import os
import ssl
import unittest
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from x_paper_radar.fetch_cmd import USER_AGENT, Fetcher, arxiv_ssl_context, fetch_paper
from x_paper_radar.paths import paper_dir, read_json

from tests.support import RootCase

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class _Response:
    def __init__(self, status: int, body: str) -> None:
        self.status = status
        self._body = body.encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> bool:
        return False


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class SslContextTests(unittest.TestCase):
    def _context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        return context

    def _select(self, *, cert_file: str | None, cafile: str | None, files: set[str]) -> tuple[ssl.SSLContext, list[str]]:
        context = self._context()
        loaded: list[str] = []

        def load(bound, path=None, capath=None, cadata=None):
            del bound, capath, cadata
            loaded.append(path)

        paths = ssl.DefaultVerifyPaths(cafile, None, "SSL_CERT_FILE", cafile or "", "SSL_CERT_DIR", "")
        env = {}
        if cert_file is not None:
            env["SSL_CERT_FILE"] = cert_file
        with patch.dict(os.environ, env, clear=False):
            if cert_file is None:
                os.environ.pop("SSL_CERT_FILE", None)
            with patch("x_paper_radar.fetch_cmd.ssl.create_default_context", return_value=context):
                with patch("x_paper_radar.fetch_cmd.ssl.get_default_verify_paths", return_value=paths):
                    with patch("x_paper_radar.fetch_cmd.os.path.isfile", side_effect=lambda path: path in files):
                        with patch.object(ssl.SSLContext, "load_verify_locations", load):
                            chosen = arxiv_ssl_context()
        return chosen, loaded

    def _assert_verification_stays_on(self, context: ssl.SSLContext) -> None:
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertNotEqual(context.verify_mode, ssl.CERT_NONE)

    def test_ssl_cert_file_skips_fallback(self) -> None:
        chosen, loaded = self._select(
            cert_file="/tmp/custom-ca.pem",
            cafile=None,
            files=set(),
        )
        self.assertEqual(loaded, [])
        self._assert_verification_stays_on(chosen)

    def test_existing_default_cafile_skips_fallback(self) -> None:
        chosen, loaded = self._select(
            cert_file=None,
            cafile="/bundle/cert.pem",
            files={"/bundle/cert.pem"},
        )
        self.assertEqual(loaded, [])
        self._assert_verification_stays_on(chosen)

    def test_missing_cafile_loads_etc_ssl_cert(self) -> None:
        for cafile in (None, "/missing/cert.pem"):
            with self.subTest(cafile=cafile):
                chosen, loaded = self._select(
                    cert_file=None,
                    cafile=cafile,
                    files={"/etc/ssl/cert.pem"},
                )
                self.assertEqual(loaded, ["/etc/ssl/cert.pem"])
                self._assert_verification_stays_on(chosen)

    def test_no_bundle_anywhere_still_verifies(self) -> None:
        chosen, loaded = self._select(cert_file=None, cafile=None, files=set())
        self.assertEqual(loaded, [])
        self._assert_verification_stays_on(chosen)

    def test_urlopen_receives_one_context(self) -> None:
        seen: list[object] = []
        sentinel = self._context()

        def opener(request, timeout=60, context=None):
            del request, timeout
            seen.append(context)
            return _Response(200, "ok")

        clock = _Clock()
        with patch("x_paper_radar.fetch_cmd.arxiv_ssl_context", return_value=sentinel):
            with patch("x_paper_radar.fetch_cmd.urllib.request.urlopen", opener):
                fetcher = Fetcher(sleep=clock.sleep, monotonic=clock.monotonic)
                fetcher.get("https://example.test/a")
                fetcher.get("https://example.test/b")
        self.assertEqual(seen, [sentinel, sentinel])
        self._assert_verification_stays_on(sentinel)


class FetchTests(RootCase):
    def _opener(self, html_status: int = 200, html_error: bool = False):
        abs_html = (FIXTURES / "abs.html").read_text(encoding="utf-8")
        paper_html = (FIXTURES / "paper.html").read_text(encoding="utf-8")
        seen: list[urllib.request.Request] = []

        def opener(request: urllib.request.Request, timeout: int = 60):
            del timeout
            seen.append(request)
            url = request.full_url
            if "/abs/" in url:
                return _Response(200, abs_html)
            if html_error:
                raise urllib.error.HTTPError(
                    url,
                    404,
                    "Not Found",
                    EmailMessage(),
                    io.BytesIO(b"missing"),
                )
            return _Response(html_status, paper_html if html_status == 200 else "missing")

        return opener, seen

    def test_fetch_writes_sections_without_network(self) -> None:
        opener, seen = self._opener()
        clock = _Clock()
        with patch(
            "x_paper_radar.fetch_cmd.urllib.request.urlopen",
            side_effect=AssertionError("network"),
        ):
            document = fetch_paper(
                "2401.00001",
                fetcher=Fetcher(opener=opener, sleep=clock.sleep, monotonic=clock.monotonic),
            )
        self.assertEqual([request.full_url for request in seen], [
            "https://arxiv.org/abs/2401.00001",
            "https://arxiv.org/html/2401.00001",
        ])
        self.assertEqual(seen[0].get_header("User-agent"), USER_AGENT)
        self.assertIn("x-paper-radar", USER_AGENT)
        self.assertEqual(clock.slept, [1.0])
        self.assertTrue(document["fulltext_available"])
        self.assertEqual(document["title"], "Widget Models")
        self.assertEqual(document["authors"], ["Ada Lovelace", "Grace Hopper"])
        self.assertEqual(document["date"], "2024-01-15")
        headings = [section["heading"] for section in document["sections"]]
        self.assertEqual(headings[0], "Abstract")
        self.assertIn("Introduction", headings)
        stored = read_json(paper_dir("2401.00001") / "paper.json")
        self.assertEqual(stored["id"], "2401.00001")
        self.assertEqual(stored["url"], "https://arxiv.org/abs/2401.00001")

    def test_missing_html_keeps_abstract_only(self) -> None:
        opener, _seen = self._opener(html_error=True)
        clock = _Clock()
        document = fetch_paper(
            "2401.00009",
            fetcher=Fetcher(opener=opener, sleep=clock.sleep, monotonic=clock.monotonic),
        )
        self.assertFalse(document["fulltext_available"])
        self.assertEqual(
            document["sections"],
            [{"number": "", "heading": "Abstract", "text": "This paper studies widgets."}],
        )

    def test_invalid_id_does_not_fetch(self) -> None:
        def opener(request, timeout=60):
            raise AssertionError("network")

        with self.assertRaises(ValueError):
            fetch_paper("../etc/passwd", fetcher=Fetcher(opener=opener))
