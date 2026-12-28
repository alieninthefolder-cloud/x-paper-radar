import json
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from x_paper_radar.check_cmd import semantic_is_fresh
from x_paper_radar.ids import is_valid_arxiv_id
from x_paper_radar.paths import project_root

_EXAMPLE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,80}$")
_ARXIV_IN_URL = re.compile(
    r"arxiv\.org/(?:abs|html|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)",
    re.IGNORECASE,
)
_VERDICT = re.compile(r"(?m)^- 판정:\s*([A-Za-z0-9_]+)\s*$")
_PAPER_FILES = ("paper.json", "draft.json", "verify.json", "trace.json", "trace.md")
_STATIC = {
    "/": "index.html",
    "/index.html": "index.html",
    "/styles.css": "styles.css",
    "/app.js": "app.js",
}
_CONTENT_TYPES = {
    "index.html": "text/html; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
}
_SECTION_CHARS = 12000
_CARD_CHARS = 500
_LOCALHOSTS = {"127.0.0.1", "localhost"}
_HOST_HEADER = re.compile(
    r"^(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?$",
    re.IGNORECASE,
)


def allowed_host(value: str) -> bool:
    """True for a local Host header, with an optional port."""
    match = _HOST_HEADER.fullmatch(value.strip())
    if match is None:
        return False
    port = match.group(1)
    if port is None:
        return True
    number = int(port)
    return 1 <= number <= 65535


def web_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "web"


def catalog(root: Path) -> list[dict]:
    """Cards for examples/*/index.md and papers/<arxiv id>/ pipeline files."""
    items = [_example_card(root, path) for path in _example_dirs(root)]
    items.extend(_paper_card(root, path) for path in _paper_dirs(root))
    items.sort(key=lambda item: (item.get("date") or "0000", item["id"]), reverse=True)
    return items


def load_item(root: Path, source: str, item_id: str) -> dict:
    """One example page or one papers/ directory. Raises ValueError or KeyError."""
    if source == "examples":
        if not _EXAMPLE_ID.fullmatch(item_id):
            raise ValueError("invalid id")
        folder = root / "examples" / item_id
        if not _contained_dir(root, folder):
            raise KeyError(item_id)
        return _example_detail(root, folder)
    if source == "papers":
        if not is_valid_arxiv_id(item_id):
            raise ValueError("invalid id")
        folder = root / "papers" / item_id.strip()
        if not _contained_dir(root, folder):
            raise KeyError(item_id)
        return _paper_detail(root, folder)
    raise ValueError("invalid source")


def make_server(root: Path, web: Path, host: str, port: int) -> ThreadingHTTPServer:
    root = root.resolve()
    web = web.resolve()
    if not (web / "index.html").is_file():
        raise FileNotFoundError(web / "index.html")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            try:
                self._dispatch()
            except Exception:
                traceback.print_exc()
                self._json(500, {"error": "internal"})

        def log_message(self, fmt: str, *args) -> None:
            return

        def _dispatch(self) -> None:
            if not allowed_host(self.headers.get("Host", "")):
                self._json(403, {"error": "forbidden host"})
                return
            parsed = urlparse(self.path)
            if parsed.path == "/favicon.ico":
                self._bytes(204, b"", "image/x-icon")
                return
            if parsed.path == "/api/catalog":
                self._json(200, {"items": catalog(root)})
                return
            if parsed.path == "/api/item":
                self._item(parse_qs(parsed.query))
                return
            name = _STATIC.get(parsed.path)
            if name is None:
                self._json(404, {"error": "not found"})
                return
            path = web / name
            if not _contained_file(web, path):
                self._json(404, {"error": "not found"})
                return
            self._bytes(200, path.read_bytes(), _CONTENT_TYPES[name])

        def _item(self, query: dict) -> None:
            source = (query.get("source") or [""])[0]
            item_id = (query.get("id") or [""])[0]
            try:
                payload = load_item(root, source, item_id)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            except KeyError:
                self._json(404, {"error": "not found"})
                return
            self._json(200, payload)

        def _json(self, code: int, payload: dict) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._bytes(code, raw, "application/json; charset=utf-8")

        def _bytes(self, code: int, raw: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

    return _ReuseServer((host, port), Handler)


def run_browse(host: str = "127.0.0.1", port: int = 8765) -> int:
    if host not in _LOCALHOSTS:
        print("browse only listens on 127.0.0.1", file=sys.stderr)
        return 1
    if port < 1 or port > 65535:
        print(f"invalid port: {port}", file=sys.stderr)
        return 1
    try:
        server = make_server(project_root(), web_dir(), "127.0.0.1", port)
    except OSError as exc:
        print(f"browse failed: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"missing {exc}", file=sys.stderr)
        return 1
    bound = server.server_address[1]
    print(f"http://127.0.0.1:{bound}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


class _ReuseServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _example_dirs(root: Path) -> list[Path]:
    base = root / "examples"
    found = []
    for child in _child_dirs(base, root):
        if _EXAMPLE_ID.fullmatch(child.name) and _contained_file(root, child / "index.md"):
            found.append(child)
    return found


def _paper_dirs(root: Path) -> list[Path]:
    base = root / "papers"
    found = []
    for child in _child_dirs(base, root):
        if not is_valid_arxiv_id(child.name):
            continue
        if _present_files(child, root, _PAPER_FILES):
            found.append(child)
    return found


def _example_card(root: Path, folder: Path) -> dict:
    record = _example_detail(root, folder, full=False)
    record.pop("markdown", None)
    record["summary"] = _clip(str(record.get("summary") or ""))
    return record


def _example_detail(root: Path, folder: Path, full: bool = True) -> dict:
    path = folder / "index.md"
    errors = []
    text = ""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        errors.append(f"index.md: {exc.__class__.__name__}")
    meta, body = _frontmatter(text.replace("\r\n", "\n"))
    title = _text(meta.get("title")).strip() or folder.name
    summary = _text(meta.get("summary")).strip()
    source_paper = _http_url(meta.get("source_paper"))
    source_post = _http_url(meta.get("source_post"))
    match = _ARXIV_IN_URL.search(source_paper)
    verdict = ""
    found = _VERDICT.search(body)
    if found:
        verdict = found.group(1)
    if "## 한 줄 요약" in body:
        kind = "explainer"
    elif "How the word travelled" in body or summary.startswith("How the word travelled"):
        kind = "trace"
    else:
        kind = "explainer"
    return {
        "source": "examples",
        "id": folder.name,
        "title": title,
        "summary": summary,
        "date": _text(meta.get("date")).strip(),
        "arxiv_id": match.group(1) if match else "",
        "kind": kind,
        "verdict": verdict,
        "authors": "",
        "source_paper": source_paper,
        "source_post": source_post,
        "draft_flag": meta.get("draft") if isinstance(meta.get("draft"), bool) else None,
        "has_trace": "How the word travelled" in body,
        "verify_passed": None,
        "files": ["index.md"] if not errors else [],
        "errors": errors,
        "markdown": body if full else None,
        "semantic_fresh": None,
    }


def _paper_card(root: Path, folder: Path) -> dict:
    record = _paper_detail(root, folder, full=False)
    for key in ("paper", "draft", "verify", "trace", "trace_markdown", "markdown"):
        record.pop(key, None)
    record["summary"] = _clip(str(record.get("summary") or ""))
    return record


def _paper_detail(root: Path, folder: Path, full: bool = True) -> dict:
    files = _present_files(folder, root, _PAPER_FILES)
    loaded = {name: _load_json(folder / name, root) for name in files if name.endswith(".json")}
    errors = [f"{name}: {err}" for name, (_data, err) in loaded.items() if err]
    paper = loaded.get("paper.json", (None, None))[0]
    draft = loaded.get("draft.json", (None, None))[0]
    verify = loaded.get("verify.json", (None, None))[0]
    trace = loaded.get("trace.json", (None, None))[0]
    trace_markdown = ""
    if "trace.md" in files:
        try:
            trace_markdown = (folder / "trace.md").read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"trace.md: {exc.__class__.__name__}")
    title = ""
    date = ""
    authors = ""
    source_paper = ""
    fulltext = None
    if isinstance(paper, dict):
        title = _text(paper.get("title")).strip()
        date = _text(paper.get("date")).strip()
        authors = _authors(paper.get("authors"))
        source_paper = _http_url(paper.get("url"))
        if isinstance(paper.get("fulltext_available"), bool):
            fulltext = paper["fulltext_available"]
    summary = ""
    verdict = ""
    source_post = ""
    if isinstance(draft, dict):
        summary = _text(draft.get("tldr")).strip()
        post = draft.get("post_check") if isinstance(draft.get("post_check"), dict) else {}
        verdict = _text(post.get("verdict")).strip()
        source_post = _http_url(draft.get("post_url"))
    elif isinstance(trace, dict) and _text(trace.get("term")).strip():
        summary = "용어 추적: " + _text(trace.get("term")).strip()
    elif isinstance(paper, dict):
        summary = _abstract_text(paper)
    if not title:
        title = folder.name
    if isinstance(draft, dict):
        kind = "explainer"
    elif isinstance(trace, dict) or trace_markdown.strip():
        kind = "trace"
    else:
        kind = "paper"
    passed = None
    if isinstance(verify, dict) and isinstance(verify.get("passed"), bool):
        passed = verify["passed"]
    fresh = None
    if isinstance(verify, dict) and isinstance(draft, dict) and "semantic" in verify:
        fresh = semantic_is_fresh(verify, draft)
    return {
        "source": "papers",
        "id": folder.name,
        "title": title,
        "summary": summary,
        "date": date,
        "arxiv_id": folder.name,
        "kind": kind,
        "verdict": verdict,
        "authors": authors,
        "source_paper": source_paper,
        "source_post": source_post,
        "draft_flag": None,
        "has_trace": isinstance(trace, dict) or bool(trace_markdown.strip()),
        "verify_passed": passed,
        "fulltext_available": fulltext,
        "files": files,
        "errors": errors,
        "markdown": None,
        "semantic_fresh": fresh,
        "paper": _public_paper(paper) if full else None,
        "draft": draft if full else None,
        "verify": verify if full else None,
        "trace": trace if full else None,
        "trace_markdown": (trace_markdown or None) if full else None,
    }


def _public_paper(paper: dict | None) -> dict | None:
    if not isinstance(paper, dict):
        return None
    sections = []
    raw_sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
    for section in raw_sections:
        if not isinstance(section, dict):
            continue
        text = _text(section.get("text"))
        sections.append(
            {
                "number": _text(section.get("number")).strip(),
                "heading": _text(section.get("heading")).strip(),
                "text": text[:_SECTION_CHARS],
                "truncated": len(text) > _SECTION_CHARS,
                "text_chars": len(text),
            }
        )
    return {
        "id": _text(paper.get("id")).strip(),
        "title": _text(paper.get("title")).strip(),
        "authors": paper.get("authors") if isinstance(paper.get("authors"), list) else _authors(paper.get("authors")),
        "date": _text(paper.get("date")).strip(),
        "url": _http_url(paper.get("url")),
        "fulltext_available": (
            paper["fulltext_available"] if isinstance(paper.get("fulltext_available"), bool) else None
        ),
        "sections": sections,
    }


def _abstract_text(paper: dict) -> str:
    sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
    fallback = ""
    for section in sections:
        if not isinstance(section, dict):
            continue
        text = _text(section.get("text")).strip()
        if not text:
            continue
        if not fallback:
            fallback = text
        if _text(section.get("heading")).strip().casefold() == "abstract":
            return text
    return fallback


def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        meta[key.strip()] = _front_value(raw.strip())
    return meta, text[end + 5 :]


def _front_value(raw: str):
    if raw == "true":
        return True
    if raw == "false":
        return False
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw.strip('"')
    return raw


def _load_json(path: Path, root: Path) -> tuple[dict | None, str | None]:
    if not _contained_file(root, path):
        return None, "refused"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, exc.__class__.__name__
    if not isinstance(data, dict):
        return None, "not_object"
    return data, None


def _present_files(folder: Path, root: Path, names: tuple[str, ...]) -> list[str]:
    return [name for name in names if _contained_file(root, folder / name)]


def _child_dirs(folder: Path, root: Path) -> list[Path]:
    if not folder.is_dir() or not _inside(root, folder):
        return []
    try:
        children = sorted(folder.iterdir(), key=lambda path: path.name)
    except OSError:
        return []
    return [child for child in children if _contained_dir(root, child)]


def _contained_dir(root: Path, path: Path) -> bool:
    if not path.is_dir():
        return False
    return _inside(root, path)


def _contained_file(root: Path, path: Path) -> bool:
    if not path.is_file():
        return False
    return _inside(root, path)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _authors(value: object) -> str:
    if isinstance(value, list):
        return ", ".join(part for part in (_text(item).strip() for item in value) if part)
    return _text(value).strip()


def _http_url(value: object) -> str:
    text = _text(value).strip()
    if text.startswith("https://") or text.startswith("http://"):
        return text
    return ""


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _clip(text: str) -> str:
    flat = " ".join(text.split())
    if len(flat) <= _CARD_CHARS:
        return flat
    return flat[: _CARD_CHARS - 1].rstrip() + "…"
