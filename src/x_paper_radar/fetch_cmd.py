import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from x_paper_radar.html_text import parse_abs_html, parse_paper_html
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, write_json

USER_AGENT = "x-paper-radar/0.1 (local research explainer; 1 request/sec)"
REQUEST_GAP_SECONDS = 1.0

Opener = Callable[..., object]


class FetchError(RuntimeError):
    pass


def arxiv_ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if os.environ.get("SSL_CERT_FILE"):
        return context
    cafile = ssl.get_default_verify_paths().cafile
    if cafile and os.path.isfile(cafile):
        return context
    if os.path.isfile("/etc/ssl/cert.pem"):
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


class Fetcher:
    def __init__(
        self,
        opener: Opener | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sleep = sleep
        self.monotonic = monotonic
        self._last: float | None = None
        if opener is None:
            self.opener: Opener = urllib.request.urlopen
            self._ssl_context: ssl.SSLContext | None = arxiv_ssl_context()
        else:
            self.opener = opener
            self._ssl_context = None

    def get(self, url: str) -> tuple[int, str]:
        if self._last is not None:
            wait = REQUEST_GAP_SECONDS - (self.monotonic() - self._last)
            if wait > 0:
                self.sleep(wait)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        open_kwargs: dict[str, object] = {"timeout": 60}
        if self._ssl_context is not None:
            open_kwargs["context"] = self._ssl_context
        try:
            try:
                with self.opener(request, **open_kwargs) as response:
                    status = int(getattr(response, "status", 200))
                    body = response.read()
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                try:
                    body = exc.read() if exc.fp is not None else b""
                finally:
                    exc.close()
        finally:
            self._last = self.monotonic()
        if isinstance(body, str):
            text = body
        else:
            text = bytes(body).decode("utf-8", errors="replace")
        return status, text


def abs_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/abs/{arxiv_id}"


def html_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/html/{arxiv_id}"


def fetch_paper(arxiv_id: str, *, fetcher: Fetcher | None = None) -> dict:
    if not is_valid_arxiv_id(arxiv_id):
        raise ValueError(f"invalid arxiv id: {arxiv_id!r}")
    arxiv_id = canonical_arxiv_id(arxiv_id)
    client = fetcher or Fetcher()
    status, abs_html = client.get(abs_url(arxiv_id))
    if status != 200:
        raise FetchError(f"arXiv abs page returned HTTP {status} for {arxiv_id}")
    meta = parse_abs_html(abs_html)
    html_status, paper_html = client.get(html_url(arxiv_id))
    sections: list[dict] = []
    fulltext = False
    if html_status == 200 and paper_html.strip():
        sections = parse_paper_html(paper_html)
        fulltext = bool(sections)
    if not fulltext:
        sections = [{"number": "", "heading": "Abstract", "text": meta.abstract}]
    elif meta.abstract and not _has_abstract(sections):
        sections.insert(0, {"number": "", "heading": "Abstract", "text": meta.abstract})
    document = {
        "id": arxiv_id,
        "title": meta.title,
        "authors": meta.authors,
        "date": meta.date,
        "url": abs_url(arxiv_id),
        "fulltext_available": fulltext,
        "sections": sections,
    }
    write_json(paper_dir(arxiv_id) / "paper.json", document)
    return document


def run_fetch(arxiv_id: str) -> int:
    try:
        document = fetch_paper(arxiv_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except FetchError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"download failed: {exc.reason}", file=sys.stderr)
        return 1
    state = "full text" if document["fulltext_available"] else "abstract only"
    print(f"{document['id']}: {document['title']} ({state})")
    print(paper_dir(document["id"]) / "paper.json")
    return 0


def _has_abstract(sections: list[dict]) -> bool:
    return any(str(section.get("heading", "")).casefold() == "abstract" for section in sections)
