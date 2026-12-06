import hashlib
import json
import os
import sys

from x_paper_radar.grok_cli import GrokCLIError, complete, structured_payload
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, read_json, write_json
from x_paper_radar.prompts import CHECK_SCHEMA, check_prompt

SUPPORTS = {"supports", "partial", "does_not_support"}
_REASON_COLUMN_CHARS = 80


def claim_quote_pairs(draft: dict) -> list[dict]:
    pairs = []
    results = draft.get("results") if isinstance(draft.get("results"), list) else []
    for index, item in enumerate(results):
        if isinstance(item, dict):
            pairs.append(_pair("result", index, item.get("claim"), item))
    limitations = draft.get("limitations") if isinstance(draft.get("limitations"), list) else []
    for index, item in enumerate(limitations):
        if isinstance(item, dict):
            pairs.append(_pair("limitation", index, item.get("text"), item))
    post = draft.get("post_check") if isinstance(draft.get("post_check"), dict) else {}
    if post:
        pairs.append(_post_pair(post))
    return pairs


def normalize_semantic(pairs: list[dict], payload: object) -> list[dict]:
    raw_items: list = []
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        raw_items = payload["items"]
    elif isinstance(payload, list):
        raw_items = payload
    by_key: dict[tuple[str, int], dict] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        index = _index(item.get("index"))
        kind = _text(item.get("kind"))
        if index is None or not kind:
            continue
        by_key[(kind, index)] = item
    semantic = []
    for pair in pairs:
        if pair.get("skip"):
            semantic.append(_skipped_post(pair))
            continue
        key = (pair["kind"], pair["index"])
        item = by_key.get(key, {})
        support = item.get("support")
        if support not in SUPPORTS:
            support = "does_not_support"
        if pair["kind"] == "limitation":
            flag = item.get("is_author_limitation")
            author: bool | None = flag if isinstance(flag, bool) else False
        else:
            author = None
        reason = item.get("reason")
        semantic.append(
            {
                "kind": pair["kind"],
                "index": pair["index"],
                "support": support,
                "is_author_limitation": author,
                "reason": reason if isinstance(reason, str) else "",
            }
        )
    return semantic


def draft_claims_sha256(draft: dict) -> str:
    results = draft.get("results") if isinstance(draft.get("results"), list) else []
    limitations = draft.get("limitations") if isinstance(draft.get("limitations"), list) else []
    post = draft.get("post_check") if isinstance(draft.get("post_check"), dict) else None
    payload = {
        "results": [
            {"claim": _text(item.get("claim")), "quote": _text(item.get("quote"))}
            for item in results
            if isinstance(item, dict)
        ],
        "limitations": [
            {"text": _text(item.get("text")), "quote": _text(item.get("quote"))}
            for item in limitations
            if isinstance(item, dict)
        ],
        "post_check": None
        if post is None
        else {
            "post_claim": _text(post.get("post_claim")),
            "quote": _text(post.get("quote")),
            "verdict": _text(post.get("verdict")).strip(),
            "explanation": _text(post.get("explanation")),
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def semantic_block(draft: dict, items: list) -> dict:
    return {"draft_sha256": draft_claims_sha256(draft), "items": items}


def semantic_is_fresh(verify: dict, draft: dict) -> bool:
    block = verify.get("semantic")
    if not isinstance(block, dict) or not isinstance(block.get("items"), list):
        return False
    return block.get("draft_sha256") == draft_claims_sha256(draft)


def semantic_items(verify: dict) -> list | None:
    block = verify.get("semantic")
    if isinstance(block, dict) and isinstance(block.get("items"), list):
        return block["items"]
    if isinstance(block, list):
        return block
    return None


def semantic_refused(verify: dict) -> bool:
    if "semantic" not in verify:
        return False
    items = semantic_items(verify)
    if items is None:
        return True
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("support") == "does_not_support":
            return True
        if item.get("kind") == "limitation" and item.get("is_author_limitation") is False:
            return True
    return False


def format_semantic_table(items: list[dict]) -> str:
    headers = ["kind", "index", "support", "author_limitation", "reason"]
    rows: list[list[str]] = []
    for item in items:
        reason = _text(item.get("reason")).replace("\n", " ")
        if len(reason) > _REASON_COLUMN_CHARS:
            reason = reason[: _REASON_COLUMN_CHARS - 3] + "..."
        rows.append(
            [
                _text(item.get("kind")),
                str(item.get("index", "")),
                _text(item.get("support")),
                _author_cell(item.get("is_author_limitation")),
                reason,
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
        lines.append("(no pairs)")
    else:
        lines.extend(format_row(row) for row in rows)
    return "\n".join(lines)


def run_check(arxiv_id: str) -> int:
    if not is_valid_arxiv_id(arxiv_id):
        print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
        return 1
    arxiv_id = canonical_arxiv_id(arxiv_id)
    folder = paper_dir(arxiv_id)
    draft_path = folder / "draft.json"
    verify_path = folder / "verify.json"
    for path in (draft_path, verify_path):
        if not path.is_file():
            print(f"missing {path}", file=sys.stderr)
            return 1
    draft = read_json(draft_path)
    pairs = claim_quote_pairs(draft)
    judged = [pair for pair in pairs if not pair.get("skip")]
    report = read_json(verify_path)
    if not judged:
        semantic = normalize_semantic(pairs, {"items": []})
        report["semantic"] = semantic_block(draft, semantic)
        write_json(verify_path, report)
        print(format_semantic_table(semantic))
        print(verify_path)
        return 0
    model = os.environ.get("RADAR_CHECK_MODEL", "").strip() or None
    try:
        call = complete(
            check_prompt(judged),
            schema=CHECK_SCHEMA,
            kind="check",
            model=model,
        )
        payload = structured_payload(call)
    except GrokCLIError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    semantic = normalize_semantic(pairs, payload)
    report["semantic"] = semantic_block(draft, semantic)
    write_json(verify_path, report)
    print(format_semantic_table(semantic))
    print(verify_path)
    return 1 if semantic_refused(report) else 0


def _post_pair(post: dict) -> dict:
    verdict = _text(post.get("verdict")).strip()
    quote = _text(post.get("quote"))
    return {
        "kind": "post_check",
        "index": 0,
        "claim": _text(post.get("post_claim")),
        "verdict": verdict,
        "explanation": _text(post.get("explanation")),
        "quote": quote,
        "section": _text(post.get("section")),
        "skip": verdict == "no_claim" and not quote.strip(),
    }


def _skipped_post(pair: dict) -> dict:
    return {
        "kind": "post_check",
        "index": pair["index"],
        "support": "n/a",
        "is_author_limitation": None,
        "reason": "no_claim",
    }


def _pair(kind: str, index: int, claim: object, item: dict) -> dict:
    return {
        "kind": kind,
        "index": index,
        "claim": _text(claim),
        "quote": _text(item.get("quote")),
        "section": _text(item.get("section")),
    }


def _index(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _author_cell(value: object) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "-"
