# x-paper-radar — SPEC v2 (changes on top of SPEC.md)

Real runs of v1 showed four problems. Fix them in phases. Keep: Python stdlib only, no pip installs,
no network in tests, all model calls through `grok_cli` (headless `grok -p`, `--tools` allowlist), tests green after each phase.

Status: Phase 1A done. Phase 1B done. Phase 1C done. Phase 2 done. Phase 3 done. Phase 4 done.

## Phase 1A — find: look where the real discussion is (problem: results were mostly title-only bot posts, max 17 likes)
Status: done. Items 1–4 below are in `radar_config.json`, the find prompt, the item schema, and `find_cmd.py`.
Evidence from a survey of X (Dec 2026): high-engagement paper posts often put the link at the end of a long post
(truncated in search results), in the author's own reply, or point to alphaxiv.org / huggingface.co/papers / lab blogs;
`url:arxiv.org` search returns mostly RSS bots with 0–1 likes.

1. New file `radar_config.json` (committed) with:
   - `allowlist`: ["dair_ai","omarsar0","rohanpaul_ai","_akhaliq","iScienceLuvr","emollick","TheTuringPost","AnthropicAI","OpenAI","GoogleDeepMind","AIatMeta","DrJimFan","askalphaxiv","simonw","HuggingPapers","jiqizhixin"]
   - `denylist` (title-only bots): ["arnaudmercier","Memoirs","SciFi","QuantumPapers","HEPPhenoPapers","TheoryPapers","OWW","HEI","MCombinatorics","FSFG","bigdata"]
   - `min_likes_general`: 300, `min_likes_allowlist`: 100
   Loaded by a small `config.py`; CLI flag `--config PATH` overrides.
2. find prompt: two strategies in one call —
   (a) allowlisted accounts' recent posts about papers (`from:` handles, chunked), and
   (b) keyword/semantic search for paper posts with `min_faves:<min_likes_general>` (X advanced search operator).
   For each candidate, if the post text has no paper link, use `x_thread_fetch` to check the author's own replies.
   Accept paper links: arxiv.org/{abs,pdf,html}/ID, alphaxiv.org/abs/ID, huggingface.co/papers/ID (these carry an arXiv id),
   doi.org/…, and other https URLs (lab blogs).
3. Schema per item adds: `paper_url` (string), `link_location` ("post"|"reply"|"none"), `is_author_post` (bool: author of the paper
   or "our paper"/"we" language), `has_claim` (bool: the post states a finding beyond the title), `engagement_source` ("tool")
   — and `arxiv_id` may be "" when the paper is not on arXiv.
4. Post-processing in code (`find_cmd.py`), deterministic and unit-tested:
   - normalize arXiv id from arxiv/alphaxiv/HF URLs; drop denylisted handles; drop items with no paper_url;
   - threshold: keep if likes >= min_likes_allowlist for allowlisted handles, else likes >= min_likes_general;
     items below threshold are kept in `rejected` with reason (not shown in the table);
   - score = likes + 2*reposts, x1.5 if allowlisted, x1.3 if is_author_post; sort desc; dedupe by arxiv_id or paper_url;
   - `fetchable` = arxiv_id non-empty.
   - items with a paper_url but no arXiv id go to `rejected` with reason `no_arxiv` (code filter, not a prompt rule).
   - Table shows: score, handle, likes, fetchable, has_claim, claim (truncated).
   - Write `runs/<date>/candidates.json` with `chosen`, `rejected`, and the config used.
   Note in README that counts come from Grok's X search tool output, not from the X API.

## Phase 1B — draft: no verdict for posts without a claim (problem: a title-only post was judged "overstated")
Status: done. `no_claim` skips the quote check, and render shows "No checkable claim in the post."
- Add verdict `no_claim` to the enum and VERDICTS. Prompt rule: if the post only restates the title/abstract or makes no
  checkable claim, verdict = no_claim, quote = "", section = "". verify must skip quote checks for no_claim.
- render: show "No checkable claim in the post." for no_claim.

## Phase 1C — draft: long papers (problem: 87-section paper took 9 min 10 s and hit the 300 s timeout once)
Status: done. Section selection, the 60000-character budget, the timeout formula below, and the slug cut are in place.
- Section selection by default: Abstract, sections whose heading or number matches intro(1)/method/approach/results/
  experiments/evaluation/discussion/limitation(s)/conclusion, plus any section whose text contains the post claim's key numbers.
  Skip References, Acknowledgments, Appendix* unless `--full`.
- Total budget `--max-chars` default 60000 (per-section cap stays 8000); record which sections were sent/skipped/truncated
  in draft.json `coverage` and print one line.
- Timeout scales: `timeout = min(900, 300 + 4 * total_chars/1000)` seconds unless RADAR_GROK_TIMEOUT is set. find and check use a 600 second default unless that variable is set.
- Fix slug: cut at a word boundary, max 60 chars, no trailing hyphen.

## Phase 2 — verify: does the quote support the claim? (problem: verify only checks the quote exists; a table caption passed as a "limitation")
Status: done. `check` writes `semantic` into `verify.json`, and render refuses on `does_not_support` or a limitation with `is_author_limitation` false unless `--allow-fail`. The model is not hardcoded: `-m` is passed only when `RADAR_CHECK_MODEL` is set. A `post_check` item is judged against the verdict and its explanation. `verify` keeps the semantic block when a hash of the draft's claims and quotes still matches.
- New `check` step after deterministic verify (also callable as `python -m x_paper_radar check ID`):
  one grok call (model `grok-4.7-build-fast` if available, fallback default) with all claim/quote pairs, schema
  `{items:[{kind,index,support:"supports"|"partial"|"does_not_support", is_author_limitation:bool|null, reason}]}`
  (`is_author_limitation` only for limitations: is the quote the authors stating a limitation/caveat?).
- Write `semantic` into verify.json. render refuses if any `does_not_support` or a limitation with
  is_author_limitation=false, unless `--allow-fail` (then add a visible warning block). Deterministic FAIL rules unchanged.
- Tests with fake grok responses.

## Phase 3 — trace: how a key term travels (WORD CHECK mode)
Status: done. Definition quotes are checked with verify. Spread rows from the model stay `verified: false`. A model `paper_abstract` row is dropped and rebuilt from `paper.json` (date, URL, first abstract sentence that contains the term), then checked with verify. An `author` row is `author_confirmed` only when its URL is an x.com status the model returned; otherwise the stage is shown as `author (unconfirmed)`. `trace ID --term T --reprocess` reapplies that step and does not call grok.
`python -m x_paper_radar trace ID --term "pain" [--lang ko]`
- Paper side (deterministic + model): find sentences in paper sections containing the term (case-insensitive, word match);
  ask grok to pick up to 3 that DEFINE or QUALIFY the term (with section). Verify these quotes deterministically like verify.
- Spread side (model with x_search + web_search): up to 8 places where the term is used about this paper: author posts,
  news headlines, viral posts, reposts in other languages. Per item: stage ("author","paper_abstract","news","viral_post","other"),
  source name, date, url, exact phrase (verbatim), quotes_around_term (bool: is the term in quote marks?),
  shift (one sentence: what the wording now implies compared with the paper's definition).
  These are marked `verified: false` (fetched by Grok, not re-checked by code).
- Output `papers/ID/trace.json` and `trace.md` (table: stage | source · date | exact phrase | quote marks | shift), paper
  definitions first. Render into the explainer when present.

## Phase 4 — README and examples
Status: done. `README.md` has the pitch, both flowcharts, the quick start, the Grok Build notes, links to the four folders in `examples/`, the checks-caught list, the measured cost table, and the limitations. The Korean explainer text stays in those example files.
- README: one-paragraph pitch; mermaid flow (find → fetch → draft → verify → check → render, and trace); how Grok Build is used
  (headless CLI, X search tools, allowlist of tools); example outputs (link the two examples + a trace example);
  "What the verifier caught" (v1 run: `1.53\times` vs `1.53×` false FAIL → normalizer fix; a title-only post judged overstated → no_claim);
  per-run time and usage table from runs/*/grok_log.jsonl; limitations (X search coverage and counts from tool output,
  arXiv HTML only, model can misread, trace spread items unverified).
