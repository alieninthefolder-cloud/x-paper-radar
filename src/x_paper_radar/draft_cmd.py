import sys

from x_paper_radar.find_cmd import engagement
from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import base_arxiv_id, canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, project_root, read_json, write_json
from x_paper_radar.prompts import DRAFT_SCHEMA, MAX_SECTION_CHARS, VERDICTS, draft_prompt
from x_paper_radar.verify_cmd import run_verify


def prepare_sections(
    sections: list[dict], max_chars: int = MAX_SECTION_CHARS
) -> tuple[list[dict], list[str]]:
    prepared: list[dict] = []
    notes: list[str] = []
    for section in sections:
        number = str(section.get("number", ""))
        heading = str(section.get("heading", ""))
        text = str(section.get("text", ""))
        truncated = False
        if max_chars >= 0 and len(text) > max_chars:
            text = text[:max_chars]
            truncated = True
            label = number or heading or "?"
            notes.append(
                f"Section {label} ({heading}) was truncated to {max_chars} characters."
            )
        prepared.append(
            {
                "number": number,
                "heading": heading,
                "text": text,
                "truncated": truncated,
            }
        )
    return prepared, notes


def lookup_post(arxiv_id: str, post_url: str) -> dict | None:
    root = project_root() / "runs"
    if not root.is_dir():
        return None
    base = base_arxiv_id(arxiv_id)
    matches: list[dict] = []
    for path in sorted(root.glob("*/candidates.json")):
        try:
            document = read_json(path)
        except (OSError, ValueError):
            continue
        items = document.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("arxiv_id", ""))
            if not item_id or base_arxiv_id(item_id) != base:
                continue
            matches.append(item)
    if post_url:
        url_matches = [item for item in matches if item.get("post_url") == post_url]
        if url_matches:
            matches = url_matches
    if not matches:
        return None
    matches.sort(key=engagement, reverse=True)
    return matches[0]


def normalize_draft_payload(data: dict) -> dict:
    for key in ("tldr", "question", "method"):
        if not isinstance(data.get(key), str):
            raise ValueError(f"draft is missing string field {key}")
    results = _quote_rows(data.get("results"), "claim")
    limitations = _quote_rows(data.get("limitations"), "text")
    post = data.get("post_check")
    if not isinstance(post, dict):
        raise ValueError("draft is missing post_check")
    verdict = post.get("verdict")
    if verdict not in VERDICTS:
        verdict = "unclear"
    return {
        "tldr": data["tldr"],
        "question": data["question"],
        "method": data["method"],
        "results": results,
        "limitations": limitations,
        "post_check": {
            "post_claim": _as_str(post.get("post_claim")),
            "verdict": verdict,
            "explanation": _as_str(post.get("explanation")),
            "quote": _as_str(post.get("quote")),
            "section": _as_str(post.get("section")),
        },
    }


def run_draft(arxiv_id: str, post_url: str = "", lang: str = "ko") -> int:
    if not is_valid_arxiv_id(arxiv_id):
        print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
        return 1
    if lang not in {"ko", "en"}:
        print("lang must be ko or en", file=sys.stderr)
        return 1
    arxiv_id = canonical_arxiv_id(arxiv_id)
    paper_path = paper_dir(arxiv_id) / "paper.json"
    if not paper_path.is_file():
        print(f"missing {paper_path}. Run fetch first.", file=sys.stderr)
        return 1
    paper = read_json(paper_path)
    sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
    prepared, notes = prepare_sections(sections)
    post = lookup_post(arxiv_id, post_url)
    claim = _as_str(post.get("post_claim")) if post else ""
    url = post_url or (_as_str(post.get("post_url")) if post else "")
    prompt = draft_prompt(
        arxiv_id=arxiv_id,
        sections=prepared,
        post_claim=claim,
        post_url=url,
        lang=lang,
        truncation_notes=notes,
    )
    try:
        call = complete(prompt, schema=DRAFT_SCHEMA, kind="draft")
        payload = structured_payload(call)
    except GrokCLIError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("draft result was not a JSON object", file=sys.stderr)
        return 1
    try:
        body = normalize_draft_payload(payload)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    document = {
        "arxiv_id": arxiv_id,
        "lang": lang,
        "post_url": url,
        "truncation_notes": notes,
        **body,
    }
    path = paper_dir(arxiv_id) / "draft.json"
    write_json(path, document)
    for note in notes:
        print(note)
    print(path)
    return run_verify(arxiv_id)


def _quote_rows(value: object, text_key: str) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("draft quote list is missing")
    rows = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("draft quote row is not an object")
        row = {
            "quote": _as_str(item.get("quote")),
            "section": _as_str(item.get("section")),
        }
        row[text_key] = _as_str(item.get(text_key))
        if text_key == "claim":
            rows.append(
                {"claim": row["claim"], "quote": row["quote"], "section": row["section"]}
            )
        else:
            rows.append(
                {"text": row["text"], "quote": row["quote"], "section": row["section"]}
            )
    return rows


def _as_str(value: object) -> str:
    if value is None:
        return ""
    return str(value)
