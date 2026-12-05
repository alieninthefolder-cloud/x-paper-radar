# x-paper-radar

Find AI papers that people are discussing on X, read the paper, and draft a short explainer.
Every quote in the draft is checked against the paper text.
A quote that is not in the cited section fails verification, and render stops.

Posts on X often overstate what a paper shows.
This tool puts the post's claim next to the paper and keeps the quote only when the paper contains it.

## How Grok Build is used

Model work goes through the local Grok Build CLI in headless mode.
No xAI API key is used.

```text
grok -p <prompt> --output-format json --json-schema <schema> --always-approve
```

The process passes `--tools` with only `x_keyword_search`, `x_semantic_search`, `x_thread_fetch`, `x_user_search`, `web_search`, `web_fetch`, `open_page`, and `open_page_with_find`.
`--always-approve` is required because a headless run refuses tool calls that need approval.
Shell and file-write tools are outside that allowlist.
Each call parses the JSON field `result` (a string) and appends `total_cost_usd` to `runs/<date>/grok_log.jsonl`.
`total_cost_usd` is omitted from the log value (stored as null) when Grok does not report a complete cost.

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
python3 -m x_paper_radar render 2401.12345 --out out
```

`draft` runs `verify` at the end.
`render` exits 1 when verification has a FAIL, unless you pass `--allow-fail`.
That flag adds a warning block at the top of `index.md`.

`fetch` requests `https://arxiv.org/abs/<id>` and `https://arxiv.org/html/<id>` at one request per second.
The User-Agent includes the project name `x-paper-radar`.

## Example output

`find` prints a table and writes `runs/<date>/candidates.json`:

```text
arxiv_id      author_handle  likes  reposts  post_claim
------------  -------------  -----  -------  -------------------
2401.00001    ada            10     1        We solved agents.
2401.00002v3  edsger         5      5        The bound is tight.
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
- arXiv HTML is not published for every paper. The tool then keeps the abstract only and sets `fulltext_available` to false.
- The model can still misread a section. The verify step is deterministic and does not call a model. Render refuses a draft that has a failed quote.
- Deduping uses the full arXiv id string. `2401.12345` and `2401.12345v2` stay as two rows.
- The tool never posts to X, never logs in, and writes only `runs/`, `papers/`, and the directory you pass to `--out`.

## License

MIT. Copyright 2026 alieninthefolder.
