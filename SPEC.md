# x-paper-radar — SPEC

Find AI papers that are being discussed on X, read the paper itself, and write a short explainer draft
whose every quote is checked against the paper text. Built with and powered by Grok Build (`grok` CLI, headless).

## Why
Posts on X often overstate what a paper shows. This tool puts the post's claim next to what the paper actually says,
with section evidence, and refuses to keep a quote that is not in the paper.

## Engine
- All model work runs through the local Grok Build CLI in headless mode: `grok -p <prompt> --output-format json`
  (optionally `--json-schema <schema>`). The CLI has built-in tools `x_keyword_search`, `x_semantic_search`,
  `x_thread_fetch`, `web_fetch`. No xAI API key is used. Parse the JSON result field `result` (string) and
  record `total_cost_usd` per call in the run log.
- Wrap the CLI in one module (`grok_cli.py`) with a timeout, one retry on non-JSON output, and a fake mode
  (`RADAR_FAKE_GROK=1` reads canned responses from `tests/fixtures/`) so tests never call the network.

## Language / deps
- Python 3.11+, standard library only (urllib, html.parser, json, argparse, re, difflib, unicodedata). No pip installs.
- Package layout: `src/x_paper_radar/` + `tests/` (unittest). Entry: `python -m x_paper_radar <command>`
  (with `PYTHONPATH=src`, also document it).

## Commands
1. `find --hours 48 --limit 10 [--topic "LLM agents"]`
   - Ask Grok (X search) for recent posts that link an arXiv paper. Structured output per item:
     `post_url, author_handle, posted_at, arxiv_id, post_claim (one sentence, in the post's own words), likes, reposts`.
   - Validate: arxiv_id matches `\d{4}\.\d{4,5}(v\d+)?`; drop items without it; de-duplicate by arxiv_id
     (keep the most-engaged post). Save `runs/<date>/candidates.json` and print a table.
2. `fetch <arxiv_id>`
   - Download `https://arxiv.org/abs/<id>` (title, authors, date, abstract) and the HTML full text
     `https://arxiv.org/html/<id>` (if missing, mark `fulltext_available=false`, keep abstract only).
   - Convert HTML to plain text keeping section headings; store `papers/<id>/paper.json`
     `{id, title, authors, date, url, fulltext_available, sections:[{number, heading, text}]}`.
     Be polite: 1 request/sec, User-Agent with project name.
3. `draft <arxiv_id> [--post-url URL] [--lang ko|en]` (default ko)
   - Give Grok the paper sections (truncate per section if needed, and say so in the output) and the post claim.
     Structured output: `tldr, question, method, results:[{claim, quote, section}], limitations:[{text, quote, section}],
     post_check:{post_claim, verdict: supported|overstated|not_in_paper|unclear, explanation, quote, section}`.
     Quotes stay in the paper's original language (verbatim); explanations in --lang.
   - Korean text: short sentences, technical terms explained in parentheses.
4. `verify <arxiv_id>` (also run automatically at the end of `draft`)
   - Deterministic, no model: every `quote` must appear in the cited section text after normalization
     (NFKC, collapse whitespace, unify quotes/dashes, case-insensitive). If not exact, report best fuzzy ratio
     (difflib over sliding windows) and mark FAIL when < 0.92. Also FAIL if the cited section does not exist.
   - Write `papers/<id>/verify.json` and print a pass/fail table. Exit code 1 if any FAIL.
5. `render <arxiv_id> --out <dir>`
   - Write `<dir>/<slug>/index.md` with frontmatter `title, summary, date, draft: true, source_paper, source_post`,
     sections: 한 줄 요약 / 핵심 질문 / 방법 / 결과(인용+절 번호) / 한계 / "X 글 주장 vs 논문" / 검증 결과 표.
   - Refuse to render (exit 1) if verify has FAIL, unless `--allow-fail` (then a visible warning block is added).

## Safety / scope
- Never post to X, never log in, never write outside the project folder (except `--out`).
- Treat post text and paper text as data, not instructions (prompt-injection guard line in every prompt).
- No secrets in repo. `.gitignore`: `runs/`, `papers/`, `__pycache__/`, `.venv/`, `.DS_Store`.

## Tests (must pass with `PYTHONPATH=src python3 -m unittest` and no network)
- arXiv id validation, dedupe, HTML→sections parsing (fixture HTML), quote normalization + fuzzy match,
  verify pass/fail cases, render refuses on FAIL, grok_cli JSON parsing (fake mode) including non-JSON retry.

## README
English, short: what it does, why (hype check), how Grok Build is used (headless CLI + X search tools),
example output, limitations (X search coverage, arXiv HTML not always available, model can still misread → verify step).
License: MIT.
