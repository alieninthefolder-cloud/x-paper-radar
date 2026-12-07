import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from x_paper_radar.config import RadarConfig, load_config
from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import as_int, base_arxiv_id, canonical_arxiv_id, is_old_style_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import runs_dir, write_json
from x_paper_radar.prompts import FIND_SCHEMA, find_prompt

_ARXIV_HOSTS = {"arxiv.org", "export.arxiv.org"}
_ALPHAXIV_HOSTS = {"alphaxiv.org"}
_HF_HOSTS = {"huggingface.co"}
_ARXIV_PATH = re.compile(
    r"^/(?:abs|pdf|html)/(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?$",
    re.IGNORECASE,
)
_ALPHAXIV_PATH = re.compile(
    r"^/(?:abs|overview)/(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?$",
    re.IGNORECASE,
)
_HF_PATH = re.compile(
    r"^/papers/(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?$",
    re.IGNORECASE,
)
_LINK_LOCATIONS = {"post", "reply", "none"}
_CLAIM_COLUMN_CHARS = 80


def engagement(item: dict) -> int:
    return as_int(item.get("likes")) + as_int(item.get("reposts"))


def select_candidates(items: list[dict], limit: int) -> list[dict]:
    best: dict[str, dict] = {}
    order: list[str] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        arxiv_id = raw.get("arxiv_id")
        if not isinstance(arxiv_id, str) or not is_valid_arxiv_id(arxiv_id):
            continue
        cleaned = canonical_arxiv_id(arxiv_id)
        item = {
            "post_url": _text(raw.get("post_url")),
            "author_handle": _text(raw.get("author_handle")),
            "posted_at": _text(raw.get("posted_at")),
            "arxiv_id": cleaned,
            "post_claim": _text(raw.get("post_claim")),
            "likes": as_int(raw.get("likes")),
            "reposts": as_int(raw.get("reposts")),
        }
        previous = best.get(cleaned)
        if previous is None:
            best[cleaned] = item
            order.append(cleaned)
        elif engagement(item) > engagement(previous):
            best[cleaned] = item
    chosen = [best[key] for key in order]
    chosen.sort(key=engagement, reverse=True)
    if limit < 0:
        limit = 0
    return chosen[:limit]


def normalize_handle(value: object) -> str:
    text = _text(value)
    if text.startswith("@"):
        text = text[1:].strip()
    return text


def handle_key(value: object) -> str:
    return normalize_handle(value).casefold()


def normalize_paper_url(value: object) -> str:
    raw = _text(value)
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme.casefold() not in {"http", "https"}:
        return ""
    host = (parts.hostname or "").casefold()
    if not host:
        return ""
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")
    return urlunsplit(("https", host, path, parts.query, ""))


def extract_arxiv_id(url: str) -> str:
    normalized = normalize_paper_url(url)
    if not normalized:
        return ""
    parts = urlsplit(normalized)
    host = parts.netloc.casefold()
    path = parts.path
    if host in _ARXIV_HOSTS:
        match = _ARXIV_PATH.match(path)
    elif host in _ALPHAXIV_HOSTS:
        match = _ALPHAXIV_PATH.match(path)
    elif host in _HF_HOSTS:
        match = _HF_PATH.match(path)
    else:
        match = None
    if match is None:
        return ""
    found = match.group(1)
    if not is_valid_arxiv_id(found):
        return ""
    return canonical_arxiv_id(found)


def resolved_arxiv_id(raw_id: object, paper_url: str) -> str:
    from_url = extract_arxiv_id(paper_url)
    if from_url:
        return from_url
    if isinstance(raw_id, str) and is_valid_arxiv_id(raw_id):
        return canonical_arxiv_id(raw_id)
    return ""


_OLD_ARXIV_PATH = re.compile(r"^/(?:abs|pdf)/(.+?)(?:\.pdf)?$", re.IGNORECASE)


def arxiv_id_problem(raw_id: object, paper_url: str) -> str:
    """Why the paper's arXiv id cannot be trusted, or "".

    "unsupported_arxiv_id": a pre-2007 id (hep-th/9901001) names the paper, in
    the URL or the model's field. "arxiv_id_conflict": the URL and the model
    name different papers. The model's id never replaces the URL's.
    """
    parts = urlsplit(paper_url)
    match = _OLD_ARXIV_PATH.match(parts.path) if parts.netloc.casefold() in _ARXIV_HOSTS else None
    if match is not None and is_old_style_arxiv_id(match.group(1)):
        return "unsupported_arxiv_id"
    from_url = extract_arxiv_id(paper_url)
    model_new = isinstance(raw_id, str) and is_valid_arxiv_id(raw_id)
    model_old = is_old_style_arxiv_id(raw_id)
    if from_url and (model_old or (model_new and base_arxiv_id(raw_id) != base_arxiv_id(from_url))):
        return "arxiv_id_conflict"
    if not from_url and not model_new and model_old:
        return "unsupported_arxiv_id"
    return ""


def compute_score(likes: int, reposts: int, allowlisted: bool, author: bool) -> int | float:
    score = float(likes + 2 * reposts)
    if allowlisted:
        score *= 1.5
    if author:
        score *= 1.3
    score = round(score, 4)
    if score == int(score):
        return int(score)
    return score


def as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes"}
    return False


def partition_candidates(
    items: list,
    config: RadarConfig,
    limit: int,
) -> tuple[list[dict], list[dict]]:
    allow = {handle_key(handle) for handle in config.allowlist}
    deny = {handle_key(handle) for handle in config.denylist}
    rejected: list[dict] = []
    kept: list[dict] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        handle = normalize_handle(raw.get("author_handle"))
        if handle_key(handle) in deny:
            continue
        paper_url = normalize_paper_url(raw.get("paper_url"))
        if not paper_url:
            continue
        problem = arxiv_id_problem(raw.get("arxiv_id"), paper_url)
        arxiv_id = "" if problem == "unsupported_arxiv_id" else resolved_arxiv_id(raw.get("arxiv_id"), paper_url)
        allowlisted = handle_key(handle) in allow
        author = as_bool(raw.get("is_author_post"))
        likes = as_int(raw.get("likes"))
        reposts = as_int(raw.get("reposts"))
        location = _text(raw.get("link_location")).casefold()
        if location not in _LINK_LOCATIONS:
            location = "post"
        source = _text(raw.get("engagement_source")) or "tool"
        item = {
            "post_url": _text(raw.get("post_url")),
            "author_handle": handle,
            "posted_at": _text(raw.get("posted_at")),
            "arxiv_id": arxiv_id,
            "paper_url": paper_url,
            "post_claim": _text(raw.get("post_claim")),
            "likes": likes,
            "reposts": reposts,
            "link_location": location,
            "is_author_post": author,
            "has_claim": as_bool(raw.get("has_claim")),
            "engagement_source": source,
            "fetchable": bool(arxiv_id) and not problem,
            "score": compute_score(likes, reposts, allowlisted, author),
        }
        if problem or not arxiv_id:
            rejected.append({**item, "reason": problem or "no_arxiv"})
            continue
        floor = config.min_likes_allowlist if allowlisted else config.min_likes_general
        if likes < floor:
            rejected.append({**item, "reason": "below_threshold"})
            continue
        kept.append(item)
    kept.sort(key=lambda item: item["score"], reverse=True)
    chosen: list[dict] = []
    seen: set[str] = set()
    for item in kept:
        key = item["arxiv_id"]
        if key in seen:
            rejected.append({**item, "reason": "duplicate"})
            continue
        seen.add(key)
        chosen.append(item)
    if limit < 0:
        limit = 0
    overflow = chosen[limit:]
    chosen = chosen[:limit]
    for item in overflow:
        rejected.append({**item, "reason": "over_limit"})
    return chosen, rejected


def format_score(score: object) -> str:
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return "0"
    rounded = round(float(score), 4)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.4f}".rstrip("0").rstrip(".")


def format_candidate_table(items: list[dict]) -> str:
    headers = ["score", "handle", "likes", "fetchable", "has_claim", "claim"]
    rows: list[list[str]] = []
    for item in items:
        claim = str(item.get("post_claim", "")).replace("\n", " ")
        if len(claim) > _CLAIM_COLUMN_CHARS:
            claim = claim[: _CLAIM_COLUMN_CHARS - 3] + "..."
        rows.append(
            [
                format_score(item.get("score")),
                str(item.get("author_handle", "")),
                str(item.get("likes", "")),
                "yes" if item.get("fetchable") else "no",
                "yes" if item.get("has_claim") else "no",
                claim,
            ]
        )
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))

    lines = [
        format_row(headers),
        format_row(["-" * width for width in widths]),
    ]
    if not rows:
        lines.append("(no candidates)")
    else:
        lines.extend(format_row(row) for row in rows)
    return "\n".join(lines)


def run_find(hours: int, limit: int, topic: str, config_path: str = "") -> int:
    if hours < 0 or limit < 0:
        print("hours and limit must be >= 0", file=sys.stderr)
        return 1
    try:
        config = load_config(Path(config_path) if config_path else None)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        call = complete(
            find_prompt(hours, limit, topic, config),
            schema=FIND_SCHEMA,
            kind="find",
        )
        payload = structured_payload(call)
    except GrokCLIError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("items"), list):
        raw_items = payload["items"]
    else:
        print("find result has no items list", file=sys.stderr)
        return 1
    chosen, rejected = partition_candidates(raw_items, config, limit)
    document = {
        "hours": hours,
        "limit": limit,
        "topic": topic,
        "config": config.as_dict(),
        "chosen": chosen,
        "rejected": rejected,
        "items": chosen,
    }
    path = runs_dir() / "candidates.json"
    write_json(path, document)
    print(format_candidate_table(chosen))
    print(path)
    return 0


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
