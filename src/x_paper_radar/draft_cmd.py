import os
import re
import sys
import unicodedata

from x_paper_radar.check_cmd import run_check
from x_paper_radar.find_cmd import engagement
from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import base_arxiv_id, canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, project_root, read_json, write_json
from x_paper_radar.prompts import DRAFT_SCHEMA, MAX_SECTION_CHARS, VERDICTS, draft_prompt
from x_paper_radar.verify_cmd import run_verify

DEFAULT_MAX_CHARS = 60000

_KEY_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{2,}")
_ABSTRACT = re.compile(r"\babstract\b", re.IGNORECASE)
_INTRO = re.compile(r"\bintro(?:duction)?\b", re.IGNORECASE)
_METHOD = re.compile(r"\b(?:method(?:s|ology)?|approach(?:es)?)\b", re.IGNORECASE)
_RESULTS = re.compile(r"\b(?:results?|experiments?|evaluation)\b", re.IGNORECASE)
_DISCUSSION = re.compile(r"\b(?:discussion|limitations?|conclusions?)\b", re.IGNORECASE)
_APPENDIX_HEADING = re.compile(r"\bappendi(?:x|ces)\b", re.IGNORECASE)
_APPENDIX_NUMBER = re.compile(r"[A-Z](?:\.\d+)*")
_ACK = re.compile(r"\backnowledg(?:e)?ments?\b", re.IGNORECASE)
_REFS = re.compile(r"\b(?:references?|bibliography)\b", re.IGNORECASE)


def key_numbers(claim: str) -> list[str]:
    text = unicodedata.normalize("NFKC", claim)
    found: list[str] = []
    for match in _KEY_NUMBER.finditer(text):
        token = match.group(0)
        if token not in found:
            found.append(token)
    return found


def text_has_key_number(text: str, numbers: list[str]) -> bool:
    if not numbers:
        return False
    folded = unicodedata.normalize("NFKC", text)
    for number in numbers:
        if re.search(rf"(?<!\d){re.escape(number)}(?!\d)", folded):
            return True
    return False


def is_intro_number(number: str) -> bool:
    return number == "1" or number.startswith("1.")


def skip_reason(number: str, heading: str, full: bool) -> str | None:
    if full:
        return None
    if _APPENDIX_HEADING.search(heading) or _APPENDIX_NUMBER.fullmatch(number):
        return "appendix"
    if _ACK.search(heading):
        return "acknowledgments"
    if _REFS.search(heading):
        return "references"
    return None


def section_is_core(number: str, heading: str) -> bool:
    if _ABSTRACT.search(heading) or _INTRO.search(heading) or is_intro_number(number):
        return True
    if _METHOD.search(heading) or _RESULTS.search(heading) or _DISCUSSION.search(heading):
        return True
    return False


def section_priority(number: str, heading: str, text: str, numbers: list[str]) -> int:
    if _ABSTRACT.search(heading):
        return 0
    if _INTRO.search(heading) or is_intro_number(number):
        return 1
    if text_has_key_number(text, numbers) and not section_is_core(number, heading):
        return 2
    if _RESULTS.search(heading):
        return 3
    if _METHOD.search(heading):
        return 4
    if _DISCUSSION.search(heading):
        return 5
    return 6


def draft_timeout_seconds(total_chars: int) -> float:
    chars = total_chars if total_chars > 0 else 0
    return min(900.0, 300.0 + 4.0 * (chars / 1000.0))


def resolve_draft_timeout(total_chars: int) -> float | None:
    raw = os.environ.get("RADAR_GROK_TIMEOUT")
    if raw is not None and raw.strip():
        return None
    return draft_timeout_seconds(total_chars)


def coverage_line(coverage: dict) -> str:
    return (
        f"coverage: sent {len(coverage.get('sent', []))}, "
        f"skipped {len(coverage.get('skipped', []))}, "
        f"truncated {len(coverage.get('truncated', []))}, "
        f"chars {coverage.get('total_chars', 0)}"
    )


def select_sections(
    sections: list,
    post_claim: str = "",
    *,
    full: bool = False,
    max_chars: int = DEFAULT_MAX_CHARS,
    per_section_chars: int = MAX_SECTION_CHARS,
) -> tuple[list[dict], list[str], dict]:
    if max_chars < 0:
        max_chars = 0
    numbers = key_numbers(post_claim)
    rows: list[dict] = []
    for index, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        number = str(section.get("number") or "")
        heading = str(section.get("heading") or "")
        text = str(section.get("text") or "")
        reason = skip_reason(number, heading, full)
        selected = reason is None and (
            full or section_is_core(number, heading) or text_has_key_number(text, numbers)
        )
        if reason is None and not selected:
            reason = "not_selected"
        rows.append(
            {
                "index": index,
                "number": number,
                "heading": heading,
                "text": text,
                "skip": reason,
                "priority": section_priority(number, heading, text, numbers),
                "selected": selected,
            }
        )
    remaining = max_chars
    allocated: dict[int, dict] = {}
    budget_skipped: set[int] = set()
    selected_rows = [row for row in rows if row["selected"]]
    for row in sorted(selected_rows, key=lambda item: (item["priority"], item["index"])):
        limit = remaining if per_section_chars < 0 else min(per_section_chars, remaining)
        if limit <= 0:
            budget_skipped.add(row["index"])
            continue
        sent_text = row["text"][:limit]
        truncated = len(row["text"]) > len(sent_text)
        allocated[row["index"]] = {
            "number": row["number"],
            "heading": row["heading"],
            "text": sent_text,
            "truncated": truncated,
        }
        remaining -= len(sent_text)
    prepared = [allocated[index] for index in sorted(allocated)]
    notes: list[str] = []
    sent: list[dict] = []
    truncated_rows: list[dict] = []
    for item in prepared:
        sent.append(
            {
                "number": item["number"],
                "heading": item["heading"],
                "chars": len(item["text"]),
                "truncated": item["truncated"],
            }
        )
        if item["truncated"]:
            label = item["number"] or item["heading"] or "?"
            notes.append(
                f"Section {label} ({item['heading']}) was truncated to {len(item['text'])} characters."
            )
            truncated_rows.append(
                {
                    "number": item["number"],
                    "heading": item["heading"],
                    "chars": len(item["text"]),
                }
            )
    skipped: list[dict] = []
    for row in rows:
        if row["index"] in allocated:
            continue
        reason = "budget" if row["index"] in budget_skipped else row["skip"]
        skipped.append(
            {
                "number": row["number"],
                "heading": row["heading"],
                "reason": reason,
            }
        )
    total = sum(item["chars"] for item in sent)
    coverage = {
        "sent": sent,
        "skipped": skipped,
        "truncated": truncated_rows,
        "total_chars": total,
        "max_chars": max_chars,
        "per_section_chars": per_section_chars,
        "full": full,
    }
    return prepared, notes, coverage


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
        items = _stored_candidates(document)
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


def run_draft(
    arxiv_id: str,
    post_url: str = "",
    lang: str = "ko",
    *,
    full: bool = False,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> int:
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
    post = lookup_post(arxiv_id, post_url)
    claim = _as_str(post.get("post_claim")) if post else ""
    url = post_url or (_as_str(post.get("post_url")) if post else "")
    prepared, notes, coverage = select_sections(
        sections,
        claim,
        full=full,
        max_chars=max_chars,
    )
    prompt = draft_prompt(
        arxiv_id=arxiv_id,
        sections=prepared,
        post_claim=claim,
        post_url=url,
        lang=lang,
        truncation_notes=notes,
    )
    try:
        call = complete(
            prompt,
            schema=DRAFT_SCHEMA,
            kind="draft",
            timeout=resolve_draft_timeout(coverage["total_chars"]),
        )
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
        "coverage": coverage,
        **body,
    }
    path = paper_dir(arxiv_id) / "draft.json"
    write_json(path, document)
    print(coverage_line(coverage))
    for note in notes:
        print(note)
    print(path)
    verify_code = run_verify(arxiv_id)
    if not (paper_dir(arxiv_id) / "verify.json").is_file():
        return verify_code
    check_code = run_check(arxiv_id)
    if verify_code != 0 or check_code != 0:
        return 1
    return 0


def _stored_candidates(document: dict) -> list:
    if "chosen" in document and isinstance(document.get("chosen"), list):
        return document["chosen"]
    items = document.get("items")
    if isinstance(items, list):
        return items
    return []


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
