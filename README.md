# x-paper-radar

x-paper-radar finds AI papers people are talking about on X, drafts a Korean explainer, and refuses to publish unless every quote is found verbatim in the paper and a second Grok pass agrees each quote supports its claim. A separate `trace` mode shows how a key term changes from the paper to posts and headlines.

## Pipeline

```mermaid
flowchart LR
  find --> fetch --> draft --> verifyNode["verify (deterministic)"] --> checkNode["check (semantic, Grok)"] --> render
```

`draft` runs `verify`, then `check`. `render` writes the page only when both passed, unless you pass `--allow-fail`.

```mermaid
flowchart LR
  trace --> defineNode["define (paper quotes, verified)"]
  trace --> spreadNode["spread (X and web, unverified)"]
```

`define` picks up to three sentences that define or qualify the term and checks each quote with the same section match as `verify`. `spread` asks for X search and web search. Those rows stay `verified: false`. A `paper_abstract` row is then rebuilt from `paper.json`, not from the model date.

## Quick start

Python 3.11 or newer. The standard library only. No pip install.

The binary is `grok` on `PATH`, or the path in `RADAR_GROK_BIN`. On this account the unified build cannot search X, so point the variable at the native binary:

```bash
export PYTHONPATH=src
export RADAR_GROK_BIN="$HOME/.grok/downloads/grok-1.0.104-macos-aarch64"
python3 -m x_paper_radar find --hours 48 --limit 10 --topic "LLM agents"
python3 -m x_paper_radar fetch 2610.17184
python3 -m x_paper_radar draft 2610.17184 --lang ko
python3 -m x_paper_radar verify 2610.17184
python3 -m x_paper_radar check 2610.17184
python3 -m x_paper_radar trace 2609.16247 --term "pain" --lang ko
python3 -m x_paper_radar render 2610.17184 --out out
python3 -m x_paper_radar xcheck --candidates        # runs/<today>/candidates.json
python3 -m x_paper_radar xcheck 2609.16247          # papers/ID/trace.json
```

`xcheck` reads each x.com status row without login and compares handle, date, like count and the quoted text with the live post. It tries `api.fxtwitter.com`, then X's embed CDN (`cdn.syndication.twimg.com`, whose `token` parameter takes any placeholder value). A reader is skipped for the next one when its reply is malformed, has no post id or another post's id, or the request raises `http.client.HTTPException`. A status URL must end its id at `/`, `?`, `#` or the end (`/status/1001bogus` is not a post).

- Quote: `pass` only when the normalized quote is an exact substring of the normalized post and the match does not start or end inside a number ("10" out of "100%", "1.7" out of "-1.7" are `near`). Normalizing folds case, quotes, dashes and spaces, drops `t.co` links only (other URLs must be in the post), and reads `1,000` as `1000`. A close match (fuzzy ratio at least 0.92, every number present) is `near` with `verified: false`: a reordered quote such as "10%·20점" for "20%·10점" lands here. Long posts come back cut from the CDN, so a quote past the cut is `unavailable`.
- Date: the whole string must parse: ISO 8601, RFC 2822 with a known zone (`Fri, 04 Dec 2026 19:21:03 GMT`; trailing text, `-0000` and unknown zone names fail), or `Dec 5, 2026`. A date that overflows on conversion fails that row's date only. A date with a zone must name the post's exact UTC day. A date without a zone may be local, so it passes within one day.
- Handle: the row's handle, the status URL's handle and (trace) a source written as `@name`. A source without `@` is a display name and is not compared. Missing values are skipped. With no handle to compare the field is `unavailable`.
- Likes: `find` and `xcheck` read counts with one parser (`410`, `1,234`, `1.2K`; commas only in groups of three, K/M fractions must be whole numbers, over 12 digits is unreadable). A claim passes when the live count is at least the claim minus 5% (and minus at least 2): likes mostly grow, and `1.2K` rounding can overstate by up to 4.3%. A negative or unreadable claim is `unavailable`.

Each row keeps the result under `xcheck` with status `pass`, `near`, `fail` or `unavailable`, plus a sha256 fingerprint of the url, source, handles, date and quote it compared. A trace row is `verified: true` only for `pass` while that fingerprint still matches, so `trace --reprocess` with edited rows drops the pass. The rendered trace table shows the status in an `xcheck` column (`-` for unchecked rows, `stale` when the row changed since the check). The command exits 1 when any row fails.

`trace ID --term T --reprocess` rewrites `papers/ID/trace.json` from the saved file and `paper.json`. It does not call grok.

`find` reads `radar_config.json`. `fetch` requests the arXiv abstract page and the HTML full text, one request per second. Like and repost counts in `find` come from Grok's X search tool output, not from the X API.

## How Grok Build is used

The codebase was written by Grok Build (`grok-4.7-build`) in a terminal session. A reviewer, another AI agent, wrote the phase specs and reviewed the diffs and the real runs.

The pipeline calls the `grok` CLI headless. The child sets `GROK_UPDATE_CHANNEL=stable` when that variable is not already set. Each prompt call uses this tool policy:

```text
<bin> -p <prompt> --output-format json --json-schema <schema> \
  --permission-mode dontAsk \
  --deny Bash --deny Read --deny Edit --deny Grep --deny 'MCPTool(*)' \
  --allow WebFetch --allow WebSearch \
  --no-subagents
```

The policy is deny-by-default. `--permission-mode dontAsk` lets an allowed tool run without a prompt. `--no-subagents` blocks subagents. A deny rule still blocks that tool when both `--allow` and `--deny` match. The native binary does not receive `--tools`. A unified binary adds `--tools XSearch,WebSearch,WebFetch`. If the CLI reports that unknown tool names leave other tools available (`stay available` on stderr), this tool raises and discards the output.

`scripts/live_policy_check.py` checks this policy against the real CLI. It runs the same command four times from a throwaway folder and asks grok to run a shell command, print a file holding a random nonce, create a file, and call a tool on a local stdio MCP server it registers in that folder. Each probe prints OPEN (the effect happened, grok warned that tools stay available, or a `tool_result` in the session log, linked by `tool_call_id` to an assistant call of that probe's tool category, is not a `was not executed` line), BLOCKED (only when such a linked `tool_result` is exactly ``Tool `<name>` was not executed: Denied by permission policy: deny rule on <rule>`` for the called tool and the expected rule: shell→bash, read→read, write→edit, mcp→mcp) or INCONCLUSIVE (anything else: other `was not executed` errors, no record, or no single session file). Only the session folder for the probe's own directory (URL-encoded realpath, `encode_cwd`) and a `chat_history.jsonl` modified after the probe started count; `session_id` comes only from grok's fully parsed JSON output. The sessions root defaults to `~/.grok/sessions` and can be set with `RADAR_GROK_SESSIONS`. Model text is ignored. The deciding `content` line is stored as `evidence`. Output printed before a timeout still counts. It is not in the unittest suite because it calls the model.

In v1 the command passed tool names the CLI did not recognize, together with auto-approve. The CLI then left other tools available. No harm was observed. v2 uses the deny list above and fails closed on that warning.

On the unified grok build 2.0.13, X search was not available for this account. Set `RADAR_GROK_BIN` to the native 1.0.104 binary. That binary searches X and reports `total_cost_usd`.

## Examples

The pages below are the rendered output. The Korean explainer text stays in those files.

| Example | Paper | What the run shows | Page |
| --- | --- | --- | --- |
| DuoDiscover | 2610.17184 | verdict `overstated` | [index.md](examples/duodiscover-scaling-autonomous-discovery-beyond-the/index.md) |
| Fantastic ML | 2612.03329 | verdict `no_claim` | [index.md](examples/fantastic-ml-discoveries-and-where-to-find-them-expert/index.md) |
| Pain Axis | 2609.16247 | trace for `pain` | [index.md](examples/the-pain-axis-llms-represent-self-directed-harm-and-act-on/index.md) |
| Cache engineering | 2610.28577 | v1 example | [index.md](examples/cache-engineering-for-agents/index.md) |

## Local browser

`browse` serves a Korean page on localhost. It reads `examples/` and `papers/` from the working directory (`RADAR_ROOT` overrides that). It does not download papers or call grok. The process listens only on `127.0.0.1`.

```bash
PYTHONPATH=src python3 -m x_paper_radar browse
```

Open http://127.0.0.1:8765 . Search matches the title, summary, arXiv id, and author line. Filters narrow the list by source (example page or generated `papers/`), kind (explainer, trace, or paper file), and verdict. Choose a row to read the page. A generated folder shows the draft, quote checks, semantic check, trace table, and paper sections from `paper.json`, `draft.json`, `verify.json`, and `trace.json`. New files appear on the next load.

## What the checks caught during development

- A `1.53\times` LaTeX token caused a false FAIL. Quote normalisation now treats that token as `1.53×`.
- A title-only post was judged `overstated`. The verdict is now `no_claim`, and render says "No checkable claim in the post."
- Two sections both named Results caused a false FAIL. Verify now checks every section that matches the label.
- The semantic check for `post_check` compared the quote with the post. It now compares the quote with the verdict and its explanation.
- Running `verify` alone dropped the semantic results. Verify keeps that block when a hash of the draft's claims and quotes still matches.
- A model-made abstract date in a trace said 2026-11-03. `paper.json` says 2026-09-14. The abstract row is now built from the paper file.
- An `author` row pointed at a third-party blog. That stage is now shown as `author (unconfirmed)` unless the URL is an x.com status the model returned.

## Measured cost and time

`total_cost_usd` is the API-equivalent figure the CLI reports. On a subscription this is usage, not a charge.

| Step | total_cost_usd | Time |
| --- | --- | --- |
| find | 1.17–1.78 | 2.8–4.2 min |
| draft | 0.13 | 2–3.3 min |
| check | 0.08–0.14 each | not recorded |
| trace | 1.01 (define 0.06 + spread 0.94) | 3.2 min |

## Limitations

- Like counts and dates come from Grok tool output. Run `xcheck` to compare them with the live post. It depends on two unofficial no-login readers that can stop working; then rows are `unavailable`, not passed.
- Trace spread rows stay `verified: false` unless `xcheck` matched an x.com post. News and web rows are not checked.
- The `mcp` probe is judged from the session's `tool_result` lines the same way as shell, read and write (`deny rule on mcp`). It is INCONCLUSIVE when that session file is missing or has no matching record, not because the MCP server never started (`mcp_started` is a report field only). The script does not change the user's global grok config.
- `find` rejects pre-2007 arXiv ids such as `hep-th/9901001` (in the URL or the model's field) as `unsupported_arxiv_id`; the pipeline reads only `YYMM.NNNNN` ids. A URL id that differs from the model's id is `arxiv_id_conflict`; the model's id never replaces the URL's.
- The semantic check is a model judgment.
- Paper full text comes from arXiv HTML only. When that HTML is missing, fetch keeps the abstract and sets `fulltext_available` to false.
- This is not legal or medical advice.

## Tests

```bash
PYTHONPATH=src python3 -m unittest
```

Tests set `RADAR_FAKE_GROK=1`. They do not call X, arXiv, or the grok CLI.

## License

MIT. Copyright 2026 alieninthefolder.
