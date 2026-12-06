# x-paper-radar

Find AI papers that people are discussing on X, read the paper, and draft a short explainer.
Every quote in the draft is checked against the paper text.
A quote that is not in the cited section fails verification, and render stops.

Posts on X often overstate what a paper shows.
This tool puts the post's claim next to the paper and keeps the quote only when the paper contains it.

## How Grok Build is used

Model work goes through the local Grok Build CLI in headless mode.
No xAI API key is used.
The binary is `grok` on `PATH`, or the path in `RADAR_GROK_BIN`.
The child process sets `GROK_UPDATE_CHANNEL=stable` when that variable is not already set.
That stops the installed `grok` from switching itself to the unified build.

```text
<bin> -p <prompt> --output-format json --json-schema <schema> \
  --permission-mode dontAsk \
  --deny Bash --deny Read --deny Edit --deny Grep --deny 'MCPTool(*)' \
  --allow WebFetch --allow WebSearch \
  --no-subagents
```

This deny-by-default policy was tested on the native binary grok 1.0.104.
X search and `web_search` ran.
`read_file`, `list_dir`, shell, and `search_replace` were denied.

`--permission-mode dontAsk` lets an allowed tool run without a prompt.
Under that mode, `web_fetch` was cancelled because `WebFetch` was not pre-approved, and the model answered with narration.
`--allow WebFetch` and `--allow WebSearch` pre-approve those two tools.
The five `--deny` rules are `Bash`, `Read`, `Edit`, `Grep`, and `MCPTool(*)`.
A deny rule still blocks that tool when both `--allow` and `--deny` match.
`--no-subagents` blocks subagents.
`--always-approve` is not used.
If stderr contains `stay available`, this tool raises and discards the output.

The native binary does not receive `--tools`.
On grok 1.0.104, `x_keyword_search`, `x_semantic_search`, `x_thread_fetch`, `x_user_search`, `open_page`, and `open_page_with_find` each print `names no tool, so other tools stay available`.
Only `web_search` and `web_fetch` are recognized names.
Passing `--tools` also sends X search through `use_tool`, and `--deny MCPTool(*)` then blocks that call.
A native version (no `[unified]`, and not starting with `grok 2.`) is started with the deny rules and no `--tools` flag.

A unified binary adds `--tools XSearch,WebSearch,WebFetch`.
Unified means the version text contains `[unified]`, or the text starts with `grok 2.`.

The unified build's X search can answer `X search is not available for this account`.
The native binary `~/.grok/downloads/grok-1.0.104-macos-aarch64` with `GROK_UPDATE_CHANNEL=stable` searches X and reports `total_cost_usd`.
Set `RADAR_GROK_BIN` to that path when the `grok` on `PATH` is the unified build.

Each call parses the JSON field `result` (a string).
On this binary the result text often starts with a narration line before the JSON.
After a markdown fence is removed, parsing keeps the last top-level JSON object or array.
If parsing still fails, the raw stdout is written to `runs/<date>/raw_<kind>_<HHMMSS>.json` and that path is printed.
The call appends `binary`, `version`, and `total_cost_usd` to `runs/<date>/grok_log.jsonl`.
`total_cost_usd` is null when Grok does not report a complete cost.
Like and repost counts come from Grok's X search tool output, not from the X API.

Tests set `RADAR_FAKE_GROK=1`.
The fake reader loads canned CLI output from `tests/fixtures/` and does not touch the network.
One retry runs when the CLI output is not JSON, or when `result` is not a string.

## Requirements

Python 3.11 or newer. The standard library only. No pip install.

Run commands from this folder:

```bash
export PYTHONPATH=src
python3 -m x_paper_radar find --hours 48 --limit 10 --topic "LLM agents"
python3 -m x_paper_radar fetch 2401.12345
python3 -m x_paper_radar draft 2401.12345 --lang ko
python3 -m x_paper_radar verify 2401.12345
python3 -m x_paper_radar check 2401.12345
python3 -m x_paper_radar trace 2401.12345 --term "pain" --lang ko
python3 -m x_paper_radar render 2401.12345 --out out
```

`find` reads `radar_config.json`. Pass `--config PATH` to use another file.
`draft` keeps a 60000-character budget (`--max-chars`). It sends the abstract, introduction, method, results, and the other core sections, and it skips references, acknowledgments, and appendices unless you pass `--full`.
`draft` runs `verify`, then `check`.
`check` asks whether a result or limitation quote supports its claim, and whether a limitation quote is the authors stating a limitation.
For a post check, it asks whether the quote supports the verdict and its explanation. An overstated verdict is supported when the quote shows that the paper says less than the post.
A `no_claim` verdict with an empty quote is not sent to the model. Its support is `n/a`.
It writes `semantic` into `verify.json`, with a sha256 of the draft's claims and quotes.
`verify` keeps that block when the hash still matches, and drops it when the draft's claims or quotes changed.
`render` prints `Semantic check not run` and adds that note to `index.md` when the block is missing or stale.
When the block matches, the verification section lists each item's support and author_limitation.
Set `RADAR_CHECK_MODEL` to pass `-m` for that call. When the variable is unset, the command has no `-m` flag.
A post that only restates the title, or states no checkable claim, gets verdict `no_claim`. Render then says "No checkable claim in the post."
`render` exits 1 when verification has a FAIL, when any semantic item is `does_not_support`, or when a limitation has `is_author_limitation` false, unless you pass `--allow-fail`.
That flag adds a warning block at the top of `index.md`.
`trace` finds sentences that contain the term, asks for up to three that define or qualify it, and checks those quotes with the same section match as `verify`.
The spread call asks for X search and web search, and for a verbatim phrase and URL. Rows from that call are stored with `verified: false`. An x.com status URL is kept as returned, including its query string.
After that call, a model row with stage `paper_abstract` is dropped. The replacement uses `paper.json`: its date, its URL, and the first abstract sentence that contains the term. That sentence is checked with the same quote match as `verify`.
A row with stage `author` has `author_confirmed: true` only when its URL is an x.com status the model returned. Any other author row is stored with `author_confirmed: false` and shown as `author (unconfirmed)`.
`trace ID --term T --reprocess` applies that normalization to the existing `trace.json` and does not call grok.
It writes `papers/<id>/trace.json` and `trace.md`.
When `trace.json` is present, `render` adds a "How the word travelled" section.
When `draft.json` is absent and `trace.json` is present, `render` writes only that trace page.

`fetch` requests `https://arxiv.org/abs/<id>` and `https://arxiv.org/html/<id>` at one request per second.
The User-Agent includes the project name `x-paper-radar`.

## Example output

`find` prints a table and writes `runs/<date>/candidates.json`:

```text
score  handle  likes  fetchable  has_claim  claim
-----  ------  -----  ---------  ---------  -------------------
400    ada     400    yes        yes        We solved agents.
320    edsger  320    yes        yes        The bound is tight.
```

`render` writes `<out>/<slug>/index.md`:

```markdown
---
title: "Widget Models"
summary: "이 논문은 위젯 모델을 다룹니다."
date: "2024-01-15"
draft: true
source_paper: "https://arxiv.org/abs/2401.00001"
source_post: "https://x.com/ada/status/1"
---

## 한 줄 요약

## 핵심 질문

## 방법

## 결과

## 한계

## X 글 주장 vs 논문

## 검증 결과
```

Quotes in 결과 and 한계 stay in the paper's language and carry a section number.
Explanations follow `--lang` (`ko` by default).

## Tests

```bash
PYTHONPATH=src python3 -m unittest
```

The tests do not call X or arXiv.

## Limitations

- X search only returns what Grok's X search tools return. Many posts are missing.
- Like and repost counts come from that tool output, not from the X API.
- arXiv HTML is not published for every paper. The tool then keeps the abstract only and sets `fulltext_available` to false.
- The model can still misread a section. The verify step is deterministic and does not call a model. Render refuses a draft that has a failed quote.
- Deduping uses the full arXiv id string. `2401.12345` and `2401.12345v2` stay as two rows.
- The tool never posts to X, never logs in, and writes only `runs/`, `papers/`, and the directory you pass to `--out`.

## License

MIT. Copyright 2026 alieninthefolder.
