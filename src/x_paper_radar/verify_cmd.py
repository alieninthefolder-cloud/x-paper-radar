import json
import re
import sys

from x_paper_radar.check_cmd import semantic_is_fresh
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.normalize import match_quote
from x_paper_radar.paths import paper_dir, read_json, write_json

_NUMBER_IN_CITE = re.compile(r"(\d+(?:\.\d+)*)")
_APPENDIX_IN_CITE = re.compile(r"\b([A-Z](?:\.\d+)+)\b")


def find_sections(sections: list[dict], cited: str) -> list[dict]:
    label = cited.strip()
    if not label:
        return []
    folded = label.casefold()
    number_match = _NUMBER_IN_CITE.search(label)
    embedded_number = number_match.group(1) if number_match else ""
    appendix_match = _APPENDIX_IN_CITE.search(label)
    embedded_appendix = appendix_match.group(1) if appendix_match else ""
    found: list[dict] = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        number = str(section.get("number") or "").strip()
        heading = str(section.get("heading") or "").strip()
        combined = f"{number} {heading}".strip()
        if (
            (number and number == label)
            or (heading and heading.casefold() == folded)
            or (combined and combined.casefold() == folded)
            or (embedded_number and number == embedded_number)
            or (embedded_appendix and number == embedded_appendix)
        ):
            found.append(section)
    return found


def _resolved_section(section: dict) -> str:
    number = str(section.get("number") or "").strip()
    heading = str(section.get("heading") or "").strip()
    return f"{number} {heading}".strip()


def iter_quotes(draft: dict):
    results = draft.get("results") if isinstance(draft.get("results"), list) else []
    for index, item in enumerate(results):
        if not isinstance(item, dict):
            continue
        yield "result", index, _text(item.get("quote")), _text(item.get("section"))
    limitations = draft.get("limitations") if isinstance(draft.get("limitations"), list) else []
    for index, item in enumerate(limitations):
        if not isinstance(item, dict):
            continue
        yield "limitation", index, _text(item.get("quote")), _text(item.get("section"))
    post = draft.get("post_check") if isinstance(draft.get("post_check"), dict) else {}
    yield "post_check", 0, _text(post.get("quote")), _text(post.get("section"))


def verify_draft(paper: dict, draft: dict) -> dict:
    sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
    post = draft.get("post_check") if isinstance(draft.get("post_check"), dict) else {}
    no_claim = _text(post.get("verdict")).strip() == "no_claim"
    checks = []
    for kind, index, quote, section in iter_quotes(draft):
        if no_claim and kind == "post_check":
            checks.append(
                {
                    "kind": kind,
                    "index": index,
                    "section": section,
                    "quote": quote,
                    "status": "PASS",
                    "reason": "no_claim",
                    "ratio": None,
                }
            )
            continue
        checks.append(_check_one(sections, kind, index, quote, section))
    passed = all(check["status"] == "PASS" for check in checks)
    return {"arxiv_id": paper.get("id", ""), "passed": passed, "checks": checks}


def run_verify(arxiv_id: str) -> int:
    if not is_valid_arxiv_id(arxiv_id):
        print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
        return 1
    arxiv_id = canonical_arxiv_id(arxiv_id)
    folder = paper_dir(arxiv_id)
    paper_path = folder / "paper.json"
    draft_path = folder / "draft.json"
    if not paper_path.is_file():
        print(f"missing {paper_path}", file=sys.stderr)
        return 1
    if not draft_path.is_file():
        print(f"missing {draft_path}", file=sys.stderr)
        return 1
    paper = read_json(paper_path)
    draft = read_json(draft_path)
    report = verify_draft(paper, draft)
    report["arxiv_id"] = arxiv_id
    kept = _preserved_semantic(draft, folder / "verify.json")
    if kept is not None:
        report["semantic"] = kept
    write_json(folder / "verify.json", report)
    _print_table(report["checks"])
    print(folder / "verify.json")
    return 0 if report["passed"] else 1


def _preserved_semantic(draft: dict, path) -> dict | None:
    if not path.is_file():
        return None
    try:
        old = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    block = old.get("semantic")
    if isinstance(block, dict) and semantic_is_fresh({"semantic": block}, draft):
        return block
    return None


def _check_one(sections: list[dict], kind: str, index: int, quote: str, section: str) -> dict:
    base = {"kind": kind, "index": index, "section": section, "quote": quote}
    if not quote.strip():
        return {**base, "status": "FAIL", "reason": "empty_quote", "ratio": None}
    matches = find_sections(sections, section)
    if not matches:
        return {**base, "status": "FAIL", "reason": "missing_section", "ratio": None}
    ambiguous = len(matches) > 1
    best_fail: tuple[dict, object] | None = None
    for cited in matches:
        found = match_quote(quote, str(cited.get("text") or ""))
        if found.status == "PASS":
            return {
                **base,
                "section": _resolved_section(cited),
                "status": "PASS",
                "reason": _with_ambiguity(found.reason, ambiguous),
                "ratio": found.ratio,
            }
        if best_fail is None or _ratio_of(found) > _ratio_of(best_fail[1]):
            best_fail = (cited, found)
    cited, found = best_fail
    return {
        **base,
        "section": _resolved_section(cited),
        "status": found.status,
        "reason": _with_ambiguity(found.reason, ambiguous),
        "ratio": found.ratio,
    }


def _with_ambiguity(reason: str, ambiguous: bool) -> str:
    if ambiguous:
        return f"{reason} ambiguous_label"
    return reason


def _ratio_of(found: object) -> float:
    ratio = getattr(found, "ratio", None)
    if isinstance(ratio, (int, float)):
        return float(ratio)
    return -1.0


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _print_table(checks: list[dict]) -> None:
    headers = ["status", "kind", "index", "section", "ratio", "reason"]
    rows = []
    for check in checks:
        ratio = check.get("ratio")
        ratio_text = "-" if ratio is None else f"{ratio:.3f}"
        rows.append(
            [
                str(check["status"]),
                str(check["kind"]),
                str(check["index"]),
                str(check["section"]),
                ratio_text,
                str(check["reason"]),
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
    for row in rows:
        print(format_row(row))
