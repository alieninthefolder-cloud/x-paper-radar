import re
import sys

from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.prompts import (
    TRACE_DEFINE_SCHEMA,
    TRACE_SPREAD_SCHEMA,
    trace_define_prompt,
    trace_spread_prompt,
)
from x_paper_radar.verify_cmd import _check_one, _resolved_section
from x_paper_radar.xcheck_cmd import claim_fingerprint, trace_claim, trace_row_verified

MAX_DEFINITIONS = 3
MAX_SPREAD = 8
MAX_CANDIDATES = 40
STAGES = {"author", "paper_abstract", "news", "viral_post", "other"}
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_X_STATUS = re.compile(
    r"^https?://(?:www\.)?x\.com/[^/?#\s]+/status/\d+",
    re.IGNORECASE,
)


def term_pattern(term: str) -> re.Pattern[str] | None:
    word = term.strip()
    if not word:
        return None
    return re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)


def sentences_with_term(sections: object, term: str) -> list[dict]:
    pattern = term_pattern(term)
    if pattern is None or not isinstance(sections, list):
        return []
    found: list[dict] = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        text = str(section.get("text") or "")
        label = _resolved_section(section)
        for sentence in _sentences(text):
            if pattern.search(sentence):
                found.append({"section": label, "quote": sentence})
                if len(found) >= MAX_CANDIDATES:
                    return found
    return found


def verify_definitions(sections: object, items: object) -> list[dict]:
    section_list = sections if isinstance(sections, list) else []
    raw = items if isinstance(items, list) else []
    checked: list[dict] = []
    for item in raw:
        if len(checked) >= MAX_DEFINITIONS:
            break
        if not isinstance(item, dict):
            continue
        quote = _text(item.get("quote")).strip()
        section = _text(item.get("section")).strip()
        if not quote:
            continue
        role = _text(item.get("role")).strip()
        if role not in {"define", "qualify"}:
            role = "qualify"
        result = _check_one(section_list, "definition", len(checked), quote, section)
        checked.append(
            {
                "quote": quote,
                "section": result["section"],
                "role": role,
                "verified": result["status"] == "PASS",
                "status": result["status"],
                "reason": result["reason"],
                "ratio": result["ratio"],
            }
        )
    return checked


def normalize_spread(items: object) -> list[dict]:
    raw = items if isinstance(items, list) else []
    spread: list[dict] = []
    for item in raw:
        if len(spread) >= MAX_SPREAD:
            break
        if not isinstance(item, dict):
            continue
        phrase = _text(item.get("phrase")).strip()
        if not phrase:
            continue
        stage = _text(item.get("stage")).strip()
        if stage not in STAGES:
            stage = "other"
        flag = item.get("quotes_around_term")
        spread.append(
            {
                "stage": stage,
                "source": _text(item.get("source")).strip(),
                "date": _text(item.get("date")).strip(),
                "url": spread_url(item.get("url")),
                "phrase": phrase,
                "quotes_around_term": flag if isinstance(flag, bool) else False,
                "shift": _text(item.get("shift")).strip(),
                "verified": False,
            }
        )
    return spread


def spread_url(value: object) -> str:
    text = _text(value).strip()
    if _X_STATUS.match(text):
        return text
    return text


def normalize_trace(trace: dict, paper: dict) -> dict:
    term = _text(trace.get("term")).strip()
    raw = trace.get("spread") if isinstance(trace.get("spread"), list) else []
    kept: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        stage = _text(item.get("stage")).strip()
        if stage.casefold() == "paper_abstract":
            continue
        row = dict(item)
        row["verified"] = trace_row_verified(row)
        if stage.casefold() == "author":
            url = spread_url(row.get("url"))
            row["stage"] = "author"
            row["url"] = url
            row["author_confirmed"] = _model_author_confirmed(url)
        else:
            row.pop("author_confirmed", None)
        kept.append(row)
    abstract = _paper_abstract_row(paper, term)
    report = dict(trace)
    report["spread"] = ([abstract] if abstract is not None else []) + kept
    return report


def _model_author_confirmed(url: str) -> bool:
    return _X_STATUS.match(url) is not None


def _paper_abstract_row(paper: dict, term: str) -> dict | None:
    sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
    pattern = term_pattern(term)
    if pattern is None:
        return None
    abstract = None
    for section in sections:
        if isinstance(section, dict) and str(section.get("heading") or "").strip().casefold() == "abstract":
            abstract = section
            break
    if abstract is None:
        return None
    phrase = ""
    for sentence in _sentences(str(abstract.get("text") or "")):
        if pattern.search(sentence):
            phrase = sentence
            break
    if not phrase:
        return None
    result = _check_one(sections, "paper_abstract", 0, phrase, _resolved_section(abstract))
    verified = result["status"] == "PASS"
    shift = "" if verified else f"FAIL: {result['reason']}"
    return {
        "stage": "paper_abstract",
        "source": "arXiv",
        "date": _text(paper.get("date")).strip(),
        "url": _text(paper.get("url")).strip(),
        "phrase": phrase,
        "quotes_around_term": False,
        "shift": shift,
        "verified": verified,
        "status": result["status"],
        "reason": result["reason"],
        "ratio": result["ratio"],
    }


def trace_table_lines(trace: dict) -> list[str]:
    lines = [
        "| stage | source · date | exact phrase | quote marks | shift | xcheck |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    rows = list(_rows(trace))
    if not rows:
        lines.append("| - | - | - | - | - | - |")
    for row in rows:
        lines.append("| " + " | ".join(_cell(part) for part in row) + " |")
    lines.append("")
    return lines


def trace_section_lines(trace: dict) -> list[str]:
    term = _text(trace.get("term")).strip()
    return ["## How the word travelled", "", f"Term: {term}", "", *trace_table_lines(trace)]


def trace_document(trace: dict) -> str:
    term = _text(trace.get("term")).strip()
    lines = ["# How the word travelled", "", f"Term: {term}", "", *trace_table_lines(trace)]
    return "\n".join(lines).rstrip() + "\n"


def run_trace(
    arxiv_id: str,
    term: str,
    lang: str | None = None,
    reprocess: bool = False,
) -> int:
    word = term.strip()
    if not word:
        print("trace needs a term", file=sys.stderr)
        return 1
    if not is_valid_arxiv_id(arxiv_id):
        print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
        return 1
    arxiv_id = canonical_arxiv_id(arxiv_id)
    folder = paper_dir(arxiv_id)
    paper_path = folder / "paper.json"
    if not paper_path.is_file():
        print(f"missing {paper_path}", file=sys.stderr)
        return 1
    paper = read_json(paper_path)
    if reprocess:
        trace_path = folder / "trace.json"
        if not trace_path.is_file():
            print(f"missing {trace_path}", file=sys.stderr)
            return 1
        report = read_json(trace_path)
        report["arxiv_id"] = arxiv_id
        report["term"] = word
        if lang is not None:
            report["lang"] = lang
        report = normalize_trace(report, paper)
    else:
        chosen = "ko" if lang is None else lang
        sections = paper.get("sections") if isinstance(paper.get("sections"), list) else []
        title = _text(paper.get("title"))
        candidates = sentences_with_term(sections, word)
        try:
            definitions = _define(word, title, sections, candidates)
            verified = [item for item in definitions if item["verified"]]
            spread = _spread(word, title, arxiv_id, chosen, verified)
        except GrokCLIError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        report = normalize_trace(
            {
                "arxiv_id": arxiv_id,
                "term": word,
                "lang": chosen,
                "definitions": definitions,
                "spread": spread,
            },
            paper,
        )
    write_json(folder / "trace.json", report)
    (folder / "trace.md").write_text(trace_document(report), encoding="utf-8")
    _print_table(report)
    print(folder / "trace.json")
    return _trace_status(report)


def _define(term: str, title: str, sections: list, candidates: list[dict]) -> list[dict]:
    if not candidates:
        return []
    call = complete(
        trace_define_prompt(term=term, title=title, candidates=candidates),
        schema=TRACE_DEFINE_SCHEMA,
        kind="trace_define",
    )
    payload = structured_payload(call)
    items = _items(payload)
    return verify_definitions(sections, items)


def _spread(
    term: str,
    title: str,
    arxiv_id: str,
    lang: str,
    definitions: list[dict],
) -> list[dict]:
    call = complete(
        trace_spread_prompt(
            term=term,
            title=title,
            arxiv_id=arxiv_id,
            lang=lang,
            definitions=definitions,
        ),
        schema=TRACE_SPREAD_SCHEMA,
        kind="trace_spread",
    )
    return normalize_spread(_items(structured_payload(call)))


def _trace_status(report: dict) -> int:
    definitions = report.get("definitions") if isinstance(report.get("definitions"), list) else []
    failed = False
    if any(not item.get("verified") for item in definitions if isinstance(item, dict)):
        print("trace: a definition quote did not match the paper", file=sys.stderr)
        failed = True
    spread = report.get("spread") if isinstance(report.get("spread"), list) else []
    abstract = next(
        (
            item
            for item in spread
            if isinstance(item, dict) and item.get("stage") == "paper_abstract"
        ),
        None,
    )
    if abstract is not None and abstract.get("verified") is not True:
        print("trace: the abstract sentence did not match the paper", file=sys.stderr)
        failed = True
    return 1 if failed else 0


def _items(payload: object) -> list:
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return payload["items"]
    if isinstance(payload, list):
        return payload
    return []


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    if not flat:
        return []
    return [part.strip() for part in _SENTENCE_SPLIT.split(flat) if part.strip()]


def _rows(trace: dict):
    definitions = trace.get("definitions") if isinstance(trace.get("definitions"), list) else []
    for item in definitions:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if item.get("verified") is True:
            shift = "defines the term" if role == "define" else "qualifies the term"
        else:
            shift = f"FAIL: {item.get('reason', '')}"
        yield ("paper", _text(item.get("section")), _text(item.get("quote")), "-", shift, "-")
    spread = trace.get("spread") if isinstance(trace.get("spread"), list) else []
    for item in spread:
        if not isinstance(item, dict):
            continue
        source = _text(item.get("source")).strip()
        date = _text(item.get("date")).strip()
        when = f"{source} · {date}" if date else source
        marks = "yes" if item.get("quotes_around_term") is True else "no"
        yield (
            _stage_label(item),
            when,
            _text(item.get("phrase")),
            marks,
            _text(item.get("shift")),
            _xcheck_label(item),
        )


def _xcheck_label(item: dict) -> str:
    """pass/near/fail/unavailable, "stale" when the row changed since xcheck, "-" when unchecked."""
    result = item.get("xcheck")
    if not isinstance(result, dict):
        return "-"
    if result.get("fingerprint") != claim_fingerprint(item.get("url"), trace_claim(item)):
        return "stale"
    status = _text(result.get("status"))
    return status if status in {"pass", "near", "fail", "unavailable"} else "-"


def _print_table(trace: dict) -> None:
    headers = ["stage", "source · date", "exact phrase", "quote marks", "shift", "xcheck"]
    rows = [list(row) for row in _rows(trace)]
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))

    print(format_row(headers))
    print(format_row(["-" * width for width in widths]))
    if rows:
        for row in rows:
            print(format_row(row))
    else:
        print("(no rows)")


def _stage_label(item: dict) -> str:
    stage = _text(item.get("stage")).strip()
    if stage == "author" and item.get("author_confirmed") is not True:
        return "author (unconfirmed)"
    return stage


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value)
