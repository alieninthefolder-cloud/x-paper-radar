import argparse
import sys

from x_paper_radar.browse_cmd import run_browse
from x_paper_radar.check_cmd import run_check
from x_paper_radar.draft_cmd import DEFAULT_MAX_CHARS, run_draft
from x_paper_radar.fetch_cmd import run_fetch
from x_paper_radar.find_cmd import run_find
from x_paper_radar.grok_cli import GrokCLIError
from x_paper_radar.render_cmd import run_render
from x_paper_radar.trace_cmd import run_trace
from x_paper_radar.verify_cmd import run_verify
from x_paper_radar.xcheck_cmd import run_xcheck


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="x_paper_radar")
    sub = parser.add_subparsers(dest="command", required=True)

    find = sub.add_parser("find", help="find recent X posts that link an arXiv paper")
    find.add_argument("--hours", type=int, default=48)
    find.add_argument("--limit", type=int, default=10)
    find.add_argument("--topic", default="")
    find.add_argument("--config", default="", help="path to radar_config.json")
    find.set_defaults(
        func=lambda args: run_find(args.hours, args.limit, args.topic, args.config)
    )

    fetch = sub.add_parser("fetch", help="download an arXiv abstract and HTML full text")
    fetch.add_argument("arxiv_id")
    fetch.set_defaults(func=lambda args: run_fetch(args.arxiv_id))

    draft = sub.add_parser("draft", help="draft an explainer and verify its quotes")
    draft.add_argument("arxiv_id")
    draft.add_argument("--post-url", default="")
    draft.add_argument("--lang", choices=["ko", "en"], default="ko")
    draft.add_argument("--full", action="store_true", help="send every section, including references and appendices")
    draft.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    draft.set_defaults(
        func=lambda args: run_draft(
            args.arxiv_id,
            args.post_url,
            args.lang,
            full=args.full,
            max_chars=args.max_chars,
        )
    )

    verify = sub.add_parser("verify", help="check every quote against the cited section")
    verify.add_argument("arxiv_id")
    verify.set_defaults(func=lambda args: run_verify(args.arxiv_id))

    check = sub.add_parser("check", help="judge whether each quote supports its claim")
    check.add_argument("arxiv_id")
    check.set_defaults(func=lambda args: run_check(args.arxiv_id))

    trace = sub.add_parser("trace", help="trace how a term travels from the paper")
    trace.add_argument("arxiv_id")
    trace.add_argument("--term", required=True)
    trace.add_argument("--lang", choices=["ko", "en"], default=None)
    trace.add_argument(
        "--reprocess",
        action="store_true",
        help="normalize the existing trace.json and do not call grok",
    )
    trace.set_defaults(
        func=lambda args: run_trace(
            args.arxiv_id,
            args.term,
            args.lang,
            reprocess=args.reprocess,
        )
    )

    xcheck = sub.add_parser("xcheck", help="compare saved X rows with the live post (no login)")
    xcheck.add_argument("arxiv_id", nargs="?", default=None, help="check papers/ID/trace.json")
    xcheck.add_argument(
        "--candidates",
        nargs="?",
        const="",
        default=None,
        help="check a candidates.json (default runs/<today>/candidates.json)",
    )
    xcheck.set_defaults(func=lambda args: run_xcheck(args.arxiv_id, args.candidates))

    browse = sub.add_parser("browse", help="serve a local Korean page for examples and papers")
    browse.add_argument("--host", default="127.0.0.1")
    browse.add_argument("--port", type=int, default=8765)
    browse.set_defaults(func=lambda args: run_browse(args.host, args.port))

    render = sub.add_parser("render", help="write index.md for a verified draft")
    render.add_argument("arxiv_id")
    render.add_argument("--out", required=True)
    render.add_argument("--allow-fail", action="store_true")
    render.set_defaults(
        func=lambda args: run_render(args.arxiv_id, args.out, args.allow_fail)
    )

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except GrokCLIError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
