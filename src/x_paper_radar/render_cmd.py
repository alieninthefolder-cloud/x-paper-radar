import json
import re
import sys
import unicodedata
from pathlib import Path

from x_paper_radar.check_cmd import semantic_is_fresh, semantic_items, semantic_refused
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id
from x_paper_radar.paths import paper_dir, read_json
from x_paper_radar.trace_cmd import trace_section_lines

WARNING_BLOCK = (
    "> **WARNING:** Verification failed. Quotes in this draft did not all match the paper. "
    "Rendered because --allow-fail was set."
)
SEMANTIC_WARNING = (
    "> **WARNING:** A quote does not support its claim, or a limitation is not stated by the authors. "
    "Rendered because --allow-fail was set."
)
SEMANTIC_NOT_RUN = "Semantic check not run"


_SLUG_LIMIT = 60


def slugify(title: str, arxiv_id: str) -> str:
    decomposed = unicodedata.normalize("NFKD", title)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_text).strip("-").lower()
    slug = _cut_slug(slug, _SLUG_LIMIT)
    if slug:
        return slug
    fallback = re.sub(r"[^A-Za-z0-9]+", "-", arxiv_id).strip("-").lower()
    return _cut_slug(fallback, _SLUG_LIMIT) or "paper"


def _cut_slug(slug: str, limit: int) -> str:
    slug = slug.strip("-")
    if len(slug) <= limit:
        return slug
    head = slug[:limit]
    at_boundary = head.endswith("-") or slug[limit] == "-"
    if at_boundary:
        return head.strip("-")
    boundary = head.rfind("-")
    if boundary > 0:
        return head[:boundary].strip("-")
    return head.strip("-")


def render_markdown(
    paper: dict,
    draft: dict,
    verify: dict,
    *,
    allow_fail: bool,
    trace: dict | None = None,
) -> str:
    title = str(paper.get("title") or paper.get("id") or "")
    summary = str(draft.get("tldr") or "")
    date = str(paper.get("date") or "")
    source_paper = str(paper.get("url") or "")
    source_post = str(draft.get("post_url") or "")
    lines = [
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"summary: {json.dumps(summary, ensure_ascii=False)}",
        f"date: {json.dumps(date, ensure_ascii=False)}",
        "draft: true",
        f"source_paper: {json.dumps(source_paper, ensure_ascii=False)}",
        f"source_post: {json.dumps(source_post, ensure_ascii=False)}",
        "---",
        "",
    ]
    if allow_fail and _quote_fail(verify):
        lines.append(WARNING_BLOCK)
        lines.append("")
    if allow_fail and _semantic_fail(verify, draft):
        lines.append(SEMANTIC_WARNING)
        lines.append("")
    for note in draft.get("truncation_notes") or []:
        lines.append(f"> Note: {note}")
        lines.append("")
    lines.append(f"# {title}")
    lines.append("")
    lines.extend(_section("한 줄 요약", summary))
    lines.extend(_section("핵심 질문", str(draft.get("question") or "")))
    lines.extend(_section("방법", str(draft.get("method") or "")))
    lines.append("## 결과")
    lines.append("")
    lines.extend(_quote_blocks(draft.get("results") or [], "claim"))
    lines.append("## 한계")
    lines.append("")
    lines.extend(_quote_blocks(draft.get("limitations") or [], "text"))
    lines.extend(_post_section(draft.get("post_check") or {}))
    lines.extend(_verify_section(verify, draft))
    if trace:
        lines.extend(trace_section_lines(trace))
    return "\n".join(lines).rstrip() + "\n"


def render_trace_page(paper: dict, trace: dict) -> str:
    title = str(paper.get("title") or paper.get("id") or "")
    term = str(trace.get("term") or "")
    date = str(paper.get("date") or "")
    source_paper = str(paper.get("url") or "")
    lines = [
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"summary: {json.dumps('How the word travelled: ' + term, ensure_ascii=False)}",
        f"date: {json.dumps(date, ensure_ascii=False)}",
        "draft: false",
        f"source_paper: {json.dumps(source_paper, ensure_ascii=False)}",
        "source_post: \"\"",
        "---",
        "",
        f"# {title}",
        "",
    ]
    lines.extend(trace_section_lines(trace))
    return "\n".join(lines).rstrip() + "\n"


def run_render(arxiv_id: str, out: str, allow_fail: bool = False) -> int:
    if not is_valid_arxiv_id(arxiv_id):
        print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
        return 1
    arxiv_id = canonical_arxiv_id(arxiv_id)
    folder = paper_dir(arxiv_id)
    paper_path = folder / "paper.json"
    draft_path = folder / "draft.json"
    verify_path = folder / "verify.json"
    trace_path = folder / "trace.json"
    if not paper_path.is_file():
        print(f"missing {paper_path}", file=sys.stderr)
        return 1
    paper = read_json(paper_path)
    if draft_path.is_file():
        if not verify_path.is_file():
            print(f"missing {verify_path}", file=sys.stderr)
            return 1
        draft = read_json(draft_path)
        verify = read_json(verify_path)
        if _has_fail(verify, draft) and not allow_fail:
            if _quote_fail(verify):
                print("render refused: verification has FAIL", file=sys.stderr)
            if _semantic_fail(verify, draft):
                print("render refused: semantic check failed", file=sys.stderr)
            return 1
        if not semantic_is_fresh(verify, draft):
            print(SEMANTIC_NOT_RUN)
        text = render_markdown(
            paper,
            draft,
            verify,
            allow_fail=allow_fail and _has_fail(verify, draft),
            trace=_load_trace(trace_path),
        )
    elif trace_path.is_file():
        trace = _load_trace(trace_path)
        if trace is None:
            return 1
        text = render_trace_page(paper, trace)
    else:
        print(f"missing {draft_path}", file=sys.stderr)
        return 1
    slug = slugify(str(paper.get("title") or ""), arxiv_id)
    dest = Path(out) / slug
    dest.mkdir(parents=True, exist_ok=True)
    index = dest / "index.md"
    index.write_text(text, encoding="utf-8")
    print(index)
    return 0


def _load_trace(path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        print(f"cannot read {path}", file=sys.stderr)
        return None
    return data


def _quote_fail(verify: dict) -> bool:
    checks = verify.get("checks")
    if isinstance(checks, list) and any(item.get("status") != "PASS" for item in checks if isinstance(item, dict)):
        return True
    return verify.get("passed") is not True


def _semantic_fail(verify: dict, draft: dict) -> bool:
    return semantic_is_fresh(verify, draft) and semantic_refused(verify)


def _has_fail(verify: dict, draft: dict) -> bool:
    return _quote_fail(verify) or _semantic_fail(verify, draft)


def _section(heading: str, body: str) -> list[str]:
    text = body.strip() or "없음"
    return [f"## {heading}", "", text, ""]


def _quote_blocks(items: object, text_key: str) -> list[str]:
    if not isinstance(items, list) or not items:
        return ["없음", ""]
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        lines.append(str(item.get(text_key) or "").strip() or "없음")
        lines.append("")
        quote = str(item.get("quote") or "").strip()
        if quote:
            for quote_line in quote.splitlines() or [quote]:
                lines.append(f"> {quote_line}")
            lines.append("")
        lines.append(f"절 {item.get('section', '')}")
        lines.append("")
    return lines


def _post_section(post: object) -> list[str]:
    if not isinstance(post, dict):
        post = {}
    if post.get("verdict") == "no_claim":
        return [
            "## X 글 주장 vs 논문",
            "",
            "No checkable claim in the post.",
            "",
            f"- 주장: {post.get('post_claim', '')}",
            "- 판정: no_claim",
            "",
        ]
    return [
        "## X 글 주장 vs 논문",
        "",
        f"- 주장: {post.get('post_claim', '')}",
        f"- 판정: {post.get('verdict', '')}",
        f"- 설명: {post.get('explanation', '')}",
        f"- 인용 (절 {post.get('section', '')}): {post.get('quote', '')}",
        "",
    ]


def _verify_section(verify: dict, draft: dict) -> list[str]:
    lines = [
        "## 검증 결과",
        "",
        "| 항목 | 절 | 결과 | 유사도 | 판정 근거 |",
        "| --- | --- | --- | --- | --- |",
    ]
    checks = verify.get("checks") if isinstance(verify.get("checks"), list) else []
    if not checks:
        lines.append("| - | - | - | - | - |")
    for check in checks:
        if not isinstance(check, dict):
            continue
        ratio = check.get("ratio")
        ratio_text = "-" if ratio is None else f"{float(ratio):.3f}"
        item = f"{check.get('kind', '')} {check.get('index', '')}".strip()
        lines.append(
            "| {item} | {section} | {status} | {ratio} | {reason} |".format(
                item=_cell(item),
                section=_cell(check.get("section", "")),
                status=_cell(check.get("status", "")),
                ratio=_cell(ratio_text),
                reason=_cell(check.get("reason", "")),
            )
        )
    lines.append("")
    if semantic_is_fresh(verify, draft):
        lines.extend(_semantic_table(semantic_items(verify) or []))
    else:
        lines.append(SEMANTIC_NOT_RUN)
        lines.append("")
    return lines


def _semantic_table(items: list) -> list[str]:
    lines = [
        "| 항목 | support | author_limitation |",
        "| --- | --- | --- |",
    ]
    rows = [item for item in items if isinstance(item, dict)]
    if not rows:
        lines.append("| - | - | - |")
    for item in rows:
        label = f"{item.get('kind', '')} {item.get('index', '')}".strip()
        lines.append(
            "| {label} | {support} | {author} |".format(
                label=_cell(label),
                support=_cell(item.get("support", "")),
                author=_cell(_author_cell(item.get("is_author_limitation"))),
            )
        )
    lines.append("")
    return lines


def _author_cell(value: object) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "-"


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")
