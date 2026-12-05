import sys

from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import as_int, canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import runs_dir, write_json
from x_paper_radar.prompts import FIND_SCHEMA, find_prompt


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


def run_find(hours: int, limit: int, topic: str) -> int:
    if hours < 0 or limit < 0:
        print("hours and limit must be >= 0", file=sys.stderr)
        return 1
    try:
        call = complete(
            find_prompt(hours, limit, topic),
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
    chosen = select_candidates(raw_items, limit)
    document = {
        "hours": hours,
        "limit": limit,
        "topic": topic,
        "items": chosen,
    }
    path = runs_dir() / "candidates.json"
    write_json(path, document)
    _print_table(chosen)
    print(path)
    return 0


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _print_table(items: list[dict]) -> None:
    headers = ["arxiv_id", "author_handle", "likes", "reposts", "post_claim"]
    rows: list[list[str]] = []
    for item in items:
        claim = item["post_claim"].replace("\n", " ")
        if len(claim) > 80:
            claim = claim[:77] + "..."
        rows.append(
            [
                item["arxiv_id"],
                item["author_handle"],
                str(item["likes"]),
                str(item["reposts"]),
                claim,
            ]
        )
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))

    print(format_row(headers))
    print(format_row(["-" * width for width in widths]))
    if not rows:
        print("(no candidates)")
        return
    for row in rows:
        print(format_row(row))
