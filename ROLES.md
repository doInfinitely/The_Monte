# Role Board (18 agents)

## Rules
1) Pick ONE untaken role, mark it `TAKEN by <name>` and commit.
2) Only edit files listed under that role’s **Owns files**.
3) Do not edit `src/core/models.py`, `src/core/interfaces.py`, or `src/core/config.py` unless you own **Role 01 (CORE)**.
4) Every role must include:
   - unit tests (or fixture tests) for its module
   - at least one minimal “demo” entrypoint or example usage (docstring is fine)
5) Prefer Playwright via `BrowserSession`. Selenium can be optional fallback.

---

## Role 01 — CORE CONTRACTS (FOUNDATION)
**Status:** TAKEN by Cursor Agent  
**Owns files:** `src/core/*`, `tests/test_core_*`, `tests/test_etsy_rules.py`  
**Deliverables:**
- Pydantic models: `CompsRecord`, `RunResult`, `CapsConfig`, `StageTimings`, `CostMetrics`, enums
- `validate_run_result()` + `fix_etsy_listing()` and tests
- common stage names + error codes

---

## Role 02 — CACHE + KEY SCHEME + TTL
**Status:** TAKEN by Cursor Agent  
**Owns files:** `src/cache/*`, `tests/test_cache.py`  
**Deliverables:**
- Cache interface + `SQLiteCache` default
- cache keys: image→ID, query→comps, url→parsed
- TTL=24h, hit/miss counters (stored in metrics/cost)

---

## Role 03 — BROWSER WRAPPER (PLAYWRIGHT + OPTIONAL SELENIUM)
**Status:** TAKEN by Cursor Agent  
**Owns files:** `src/scrapers/browser.py`, `tests/test_browser_wrapper.py`  
**Deliverables:**
- `PlaywrightBrowserSession` implementing `BrowserSession`
- optional Selenium stub with same API

---

## Role 04 — EBAY SOLD COMPS SCRAPER
**Status:** TAKEN by Claude Agent
**Owns files:** `src/scrapers/ebay.py`, `src/scrapers/fixtures/ebay_*`, `tests/test_scraper_ebay.py`  
**Deliverables:**
- sold comps search for a query
- proof fields filled (`sold_indicator_text`, `sold_price_evidence_text`, `proof_confidence`)
- fixture-based tests

---

## Role 05 — MERCARI SOLD COMPS SCRAPER
**Status:** TAKEN by Claude Agent
**Owns files:** `src/scrapers/mercari.py`, fixtures `mercari_*`, `tests/test_scraper_mercari.py`  
**Deliverables:** same as Role 04

---

## Role 06 — POSHMARK SOLD COMPS SCRAPER
**Status:** TAKEN by Claude Agent
**Owns files:** `src/scrapers/poshmark.py`, fixtures `poshmark_*`, `tests/test_scraper_poshmark.py`  
**Deliverables:** same as Role 04

---

## Role 07 — MULTI-SOURCE SCRAPER AGGREGATOR (or MCTS if repurposed)
**Status:** TAKEN by Claude Agent
**Owns files:** `src/scrapers/aggregator.py`, `src/scrapers/base.py`, `tests/test_scraper_aggregator.py`  
**Deliverables:**
- fanout to ebay/mercari/poshmark
- enforce `max_text_comps_fetched` across sources
- partial failure behavior

> If you want MCTS split cleanly: repurpose Role 07 to own `src/mcts/*` + `scripts/mcts_run.py` and merge aggregator into Role 17.

---

## Role 08 — PRICE PARSER + NORMALIZATION
**Status:** TAKEN by Cursor Agent (Price)  
**Owns files:** `src/normalize/price.py`, `tests/test_price_parse.py`  
**Deliverables:** robust parsing of item/shipping/total, currency

---

## Role 09 — CONDITION NORMALIZATION
**Status:** TAKEN by Cursor Agent (Condition)  
**Owns files:** `src/normalize/condition.py`, `tests/test_condition.py`  
**Deliverables:** map raw condition strings -> enum grades

---

## Role 10 — BUNDLE / LOT DETECTION
**Status:** TAKEN by Cursor Agent (Bundle)  
**Owns files:** `src/normalize/bundle.py`, `tests/test_bundle.py`  
**Deliverables:** detect lots/sets/bundles by keywords + quantity hints

---

## Role 11 — DEDUPE
**Status:** TAKEN by Cursor Agent (Dedupe)  
**Owns files:** `src/normalize/dedupe.py`, `tests/test_dedupe.py`  
**Deliverables:** dedupe by source+listing_id, optional fuzzy title

---

## Role 12 — RELEVANCE + MATCH SCORING
**Status:** TAKEN by Cursor Agent (Score)  
**Owns files:** `src/normalize/score.py`, `tests/test_score.py`  
**Deliverables:** deterministic text relevance + final match scoring hooks

---

## Role 13 — FILTER + RANK PIPELINE
**Status:** TAKEN by Cursor Agent (FilterRank)  
**Owns files:** `src/normalize/filter_rank.py`, `tests/test_filter_rank.py`  
**Deliverables:** enforce max kept, remove bundles, deterministic ordering

---

## Role 14 — FAST ID + QUERY BUILDER (FAST PATH)
**Status:** TAKEN by Claude Agent
**Owns files:** `src/pipeline/fast_id.py`, `src/pipeline/query_builder.py`, `tests/test_fast_id.py`  
**Deliverables:** top 1–3 ID candidates quickly + query builder + caching hooks

---

## Role 15 — PRICING STATS + CONFIDENCE + SANITY CLAMP
**Status:** TAKEN by Cursor Agent  
**Owns files:** `src/pipeline/pricing.py`, `tests/test_pricing.py`  
**Deliverables:** median/IQR, recommended, confidence, low evidence, sanity clamp

---

## Role 16 — ETSY LISTING GENERATOR
**Status:** TAKEN by Claude Agent
**Owns files:** `src/pipeline/listing.py`, `tests/test_listing.py`  
**Deliverables:** paste-ready JSON meeting Etsy constraints via fixer

---

## Role 17 — ORCHESTRATOR + SSE STREAMING API
**Status:** TAKEN by Claude Agent
**Owns files:** `src/pipeline/orchestrator.py`, `src/pipeline/stream.py`, `src/api/app.py`, `tests/test_orchestrator.py`  
**Deliverables:**
- stage runner with budgets
- SSE event stream: `id_candidates`, `comps_partial`, `price_ready`, `listing_ready`, `run_complete`
- caps + caching ON
- best-effort completion behavior

---

## Role 18 — METRICS + BASELINE + REPORT (and MCTS if not repurposed)
**Status:** TAKEN by Claude Agent
**Owns files:** `src/metrics/*`, `scripts/baseline_10.py`, `scripts/report.py`, `tests/test_report.py`  
**Deliverables:**
- JSONL logs per run
- report: avg + p95 cost/run, latency, comps, image compares, completion, JSON validity

> If Role 07 is NOT repurposed to MCTS, then Role 18 also owns:
> - `src/mcts/*`
> - `scripts/mcts_run.py`
> - `tests/test_mcts_*.py`
