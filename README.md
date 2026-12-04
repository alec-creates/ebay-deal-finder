# eBay Deal Finder

[![CI](https://github.com/alec-creates/ebay-deal-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/alec-creates/ebay-deal-finder/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An **alert-only** eBay deal finder and price tracker built for local execution on a PC (Docker or plain Python + SQLite). Run it through the **local web dashboard**, **Discord bot**, or **CLI**—enter a product idea, exact model, or OEM part number like `32GB DDR5 6000 CL30 RAM`, `NA Miata hardtops`, `Arc'teryx Atom LT jacket M`, or `NA01-R1-810`—and get fair-market comparable pricing, outlier-cleaned Buy It Now deal verdicts with a transparent rule breakdown, ending-auction alerts with a **Max Recommended Bid**, local-pickup radius matching, and category-routed cross-marketplace links.

> **Strictly alert-only:** This application never places bids, submits offers, or purchases items. Every alert provides a direct eBay listing link and a transparent breakdown so you always decide manually.

---

## Key Capabilities

- **Deterministic Ordered Rules Engine (Zero Hosted LLMs):** Query normalization, comparable filtering, outlier rejection, deal scoring, and alert triggers run through ordered, inspectable rule pipelines (`QueryNormalizer`, `CompFilterPipeline`, `RuleBasedDealScorer`, `AlertTriggerPipeline`) with configurable thresholds in `.env`.
- **Condition-Normalized Comparable Pricing:** Buckets comps into `New`, `Open Box / Like New`, `Refurbished`, and `Used`, strips junk/parts-only/empty-box listings, removes outliers via **Modified Z-Score (MAD)** (with an IQR fallback when MAD = 0), and applies exponential recency decay (30d / 60d / 90d half-life by category).
- **Auction & Buy It Now Support:** Explicitly queries `buyingOptions:{AUCTION|FIXED_PRICE}` on the eBay Browse API, polls ending auctions with `fieldgroups=COMPACT`, tracks bid velocity, and computes a **Max Recommended Bid** anchored to condition-matched comps.
- **Local-Pickup Radius Awareness:** Defaults to ZIP **`42001`** with a **20-mile** pickup radius (configurable in `.env`, adjustable live via `/location`, and overridable per watch), passing `X-EBAY-C-ENDUSERCTX` for accurate landed shipping estimates and highlighting nearby bulky/auto-parts pickups.
- **Local Web Dashboard (`FastAPI` + `React` + `TypeScript` + `Vite`):** Runs on `127.0.0.1:8000` alongside the Discord bot from a single command (`ebay-deal-finder ui`), sharing the same `DealFinderService` and SQLite database. Includes Deal Check with interactive sold-comps charts and transparent rule-by-rule score breakdowns, Watchlist CRUD, Alerts Feed with feedback/outcome logging, Sold Comps CSV/paste import, and live Settings persistence.
- **Interactive Discord Bot (`discord.py`):** Slash commands (`/check`, `/watch`, `/list`, `/unwatch`, `/tune`, `/location`, `/import_comps`, `/outcome`), rich embeds, and interactive alert buttons (**View on eBay**, **Thumbs Up**, **Thumbs Down**, **Exclude Word**, **Snooze 24h**, **Edit Max Price**).
- **ML-Ready Architecture:** Every scored deal builds a flat numerical `DealFeatures` snapshot, every emitted alert is logged to SQLite (`alert_feedback_log`) alongside thumbs up/down feedback and outcomes, and the `DealRanker` protocol lets you swap in a locally trained ranker later without changing the pipeline.

---

## Architecture

```mermaid
flowchart LR
    U[Discord User / CLI / Browser] --> B[Discord Bot & Views]
    U --> W[FastAPI + React Web UI\n127.0.0.1:8000]
    B --> S[DealFinderService]
    W --> S
    SCH[APScheduler Tiers\n10m / 30m / 120m BIN\n5m Auction Fast-Poll] --> S

    S --> N[1. QueryNormalizer\nOrdered Rules]
    S --> EB[eBay Browse Provider\nOAuth2 + Mock Fixture Mode]
    S --> SC[SoldCompsProvider\nManual + Observe-to-End\n+ Optional 3rd-Party + Mock]

    N --> F[2. CompFilterPipeline\nOrdered Rules]
    EB --> F
    SC --> F

    F --> R[3. DealRanker\nRuleBasedDealScorer\n+ DealFeatures Snapshot]
    R --> A[4. Auction Evaluator\n& AlertTriggerPipeline]
    A --> ADV[5. MarketAdvisor\nPrice-High Tips & Links]

    S --> DB[(SQLite WAL\nwatches, sold_comps,\nalerted_items, observed_auctions,\nalert_feedback_log)]
    A --> B
```

---

## Local Web Dashboard

The local dashboard runs on your PC (`127.0.0.1:8000` by default) from a single Python process that serves both the FastAPI JSON API and the compiled React SPA, reusing `DealFinderService` and the shared SQLite database with zero duplicated scoring logic.

### Features

- **Deal Check & Market Comps:** Enter any part number, hardware spec, garment + size, or search idea to inspect the normalized query and matched rules, outlier-filtered sold-comps price-history chart (with P25/Median bands and MAD outlier toggle), Top Buy It Now deals with a transparent rule-by-rule score breakdown, Ending-Soon Auctions with a live countdown and **Max Recommended Bid**, Price-High Tips, alternatives, and cross-marketplace links.
- **Watchlist Management:** Create, edit, pause/resume, sweep, or delete recurring watches with max landed price, condition tiers, priority tier, pickup radius, and negative keyword exclusions.
- **Alerts Feed & Feedback:** Review alert history with one-click **Good Deal / Bad Deal** votes and outcome logging (`bought`, `passed`, `missed`, `bad_match`) to grow your local training dataset.
- **Import Sold Comps:** Paste comma/newline-separated landed prices or upload/paste a CSV (e.g., from Terapeak) directly into SQLite.
- **Live Settings:** Adjust default ZIP (`42001`), local-pickup radius (`20 mi`), quiet hours, and scoring thresholds in the UI with immediate SQLite persistence.

### Screenshots (Mock Mode)

#### Deal Check, Sold Comps Chart, Score Breakdown & Ending Auctions

![Deal Check Dashboard](docs/images/dashboard-check.png)

#### Watchlist Management

![Watchlist Dashboard](docs/images/dashboard-watchlist.png)

#### Alerts Feed & Outcome Tracking

![Alerts Feed Dashboard](docs/images/dashboard-alerts.png)

### Running the Web UI Locally

Build the frontend bundle once, then launch the dashboard in zero-key mock mode (auto-seeds sample watches and alerts into an empty database):

```bash
cd frontend && npm ci && npm run build && cd ..
ebay-deal-finder ui --mock
# Open http://127.0.0.1:8000
```

For frontend development with hot module reload alongside the FastAPI backend:

```bash
# Terminal 1: FastAPI backend on http://127.0.0.1:8000
ebay-deal-finder ui --mock

# Terminal 2: Vite dev server on http://127.0.0.1:5173 (proxies /api to :8000)
cd frontend && npm run dev
```

---

## Ordered Pure-Rules Engine

Every stage runs deterministic, ordered rules whose names are recorded on the resulting `SearchSpec`, `ScoredDeal`, and `AlertEvent` for full debuggability and future ML feature analysis:

1. **Query Normalization (`engine/normalizer.py`)**
   - `part_number_detector` — detects OEM/manufacturer part numbers (e.g., `NA01-R1-810`, `06H115403`)
   - `pc_hardware_spec_parser` — extracts capacity, DDR generation, MT/s speed, CAS latency (`CL30`), GPU/CPU tokens, and auto-excludes mismatched specs
   - `apparel_spec_parser` — extracts brand, model, garment type, size (`M`, `L`, etc.), and blocks replicas/knockoffs
   - `auto_parts_idea_expander` — expands enthusiast queries (e.g., `NA Miata hardtops`) with OEM aliases (`1990-1997`, `Mazda MX-5`), local-pickup preference, and accessory exclusions (`latches only`, `seal`, `cover`, `stand`)
   - `fallback_keywords` — safe generic rule for any other query
2. **Comparable Filtering (`engine/filtering.py`)**
   - `hard_exclude_phrases` — drops `for parts`, `broken`, `box only`, `read description`, `as-is`, `reproduction`, etc.
   - `bundle_and_lot_filter` — drops multi-item lots/bundles unless the query asks for one
   - `negative_keywords` — enforces watch-level and user-added exclusions
   - `spec_mismatch_filter` — rejects wrong capacity, DDR generation, CAS latency, or garment size
3. **Comparable Stats & Deal Scoring (`engine/scoring.py`)**
   - Computes landed cost (`price + shipping`), rejects outliers via MAD (`|0.6745 * (x - median) / MAD| > 3.5`, with `1.5 * IQR` fallback), and computes recency-weighted percentiles (`P10`, `P15`, `P25`, `P50`, `P65`, `P75`).
   - Ordered `ScoringRule`s apply base discount points, condition-confidence adjustments, Best Offer flexibility bonus, seller trust penalties (`<97%` feedback or `<10` score), local-pickup proximity bonus, and reserve-not-met penalties.
4. **Auction & Alert Trigger Pipeline (`engine/auction.py`, `engine/rules.py`)**
   - `bin_verdict_trigger` — fires on `GREAT` / `GOOD` Buy It Now deals, user `max_price` hits, or `>= 8%` price drops on previously alerted items
   - `auction_stage_trigger` — stages alerts by time remaining (`>2h` watchlist, `30–120m` early, `10–30m` closing, `<10m` final warning) and tightens the price threshold on high-bid-count auctions (`>= 10` bids)
   - `local_pickup_radius_trigger` — boosts local-pickup matches within your configured ZIP radius
   - `quiet_hours_suppression` — holds non-urgent alerts during quiet hours while letting `<30m` ending auctions through

---

## Sold-Data Constraint & Compliance

Building a reliable eBay deal finder requires handling eBay's API and policy reality cleanly:

- **eBay Finding API (`findCompletedItems`)** was retired in **February 2025**.
- **eBay Marketplace Insights API** (official sold-item API) is **restricted** to approved partners.
- **eBay's public sold-listings web pages** moved behind a login wall in **July 2026**, and automated scraping violates eBay's Terms of Service.

Instead of fragile or non-compliant scraping, sold comps are isolated behind a swappable `SoldCompsProvider` protocol (`providers/sold_comps.py`):

| Provider | How It Works | Cost |
|---|---|---|
| `ManualImportSoldCompsProvider` | Import CSV/JSON exports (e.g., from **eBay Terapeak / Product Research** in Seller Hub) via CLI `import-comps` or paste sale prices directly in Discord via `/import_comps`. | Free |
| `ObserveToEndSoldCompsProvider` | Automatically tracks watched auctions as they approach closing (`COMPACT` polling) and promotes ended auctions with bids (`bid_count > 0`) into your local `sold_comps` history (`source="observed"`). | Free |
| `ThirdPartyHttpSoldCompsProvider` | Optional adapter for a licensed third-party eBay sold-comps endpoint configured via `SOLD_COMPS_API_URL` and `SOLD_COMPS_API_KEY`. | Optional |
| `MockSoldCompsProvider` | Built-in realistic fixture dataset (`fixtures/sample_data.json`) covering all four query archetypes so local testing, demos, and CI run with zero API keys. | Free |

When fewer than 5 sold comps exist for a query (`LOW` confidence), the scorer automatically falls back to the **25th percentile of active Buy It Now listings** (capped at 90% of the active floor) and marks the confidence clearly in every embed.

---

## Local ML Ranker Roadmap

The codebase is structured so you can collect labeled personal deal-quality data from day one and swap in a locally trained model (e.g., LightGBM, XGBoost, or scikit-learn) later:

1. **Feature Extraction (`DealFeatures` in `models.py` / `engine/scoring.py`):** Every scored listing produces a normalized feature vector (`landed_cost`, `discount_pct`, `price_to_median_ratio`, `price_to_p25_ratio`, `comp_sample_size`, `confidence_rank`, `condition_rank`, `similarity_score`, `is_auction`, `minutes_remaining`, `bid_count`, `has_best_offer`, `seller_feedback_pct`, `seller_feedback_score`, `is_local_pickup`, `within_pickup_radius`, `category`).
2. **Automatic Alert & Feedback Logging (`alert_feedback_log` table):** Every emitted Discord alert records its full feature snapshot, rule score, verdict, and applied rule names. Clicking **Thumbs Up** / **Thumbs Down** on a Discord alert or logging `/outcome <alert_id> <bought|missed|ignored|overpriced>` updates that row in SQLite.
3. **Training Dataset Export:** Export labeled (or all) alerts as JSONL at any time:

```bash
ebay-deal-finder export-training-data --out data/training_alerts.jsonl --labeled-only
```

4. **Drop-In `DealRanker` Protocol:** Implement the two-method `DealRanker` protocol (`name` property + `score_listing(...)`) and pass it to `DealFinderService(ranker=MyLocalRanker(), ...)`—no changes to providers, Discord embeds, or scheduling required.

---

## Quick Start

### 1. Zero-Key Local Demo (Mock Fixture Mode)

Clone and run an end-to-end check immediately with no API keys:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

ebay-deal-finder check "32GB DDR5 6000 CL30 RAM" --mock
ebay-deal-finder check "NA Miata hardtops" --mock --zip 42001 --radius 20
ebay-deal-finder check "Arc'teryx Atom LT jacket M" --mock
ebay-deal-finder check "NA01-R1-810" --mock
```

### 2. Live Setup (eBay Developer API + Discord Bot)

1. **Create eBay Developer credentials** at [developer.ebay.com](https://developer.ebay.com/):
   - Create a Production keyset and copy your **App ID (Client ID)** and **Cert ID (Client Secret)**.
   - The app uses OAuth2 Client Credentials (`https://api.ebay.com/oauth/api_scope`) for the **Browse API** (`item_summary/search` and `item/{item_id}?fieldgroups=COMPACT`).
2. **Create a Discord Bot** at [discord.com/developers/applications](https://discord.com/developers/applications):
   - Create an application, add a Bot user, and copy the **Bot Token**.
   - Invite the bot to your private server with the `bot` and `applications.commands` scopes and permissions to Send Messages and Embed Links.
   - Enable Developer Mode in Discord to copy your target **Channel ID** (and optional **Guild ID** for instant slash-command syncing).
3. **Configure `.env`:**

```bash
cp .env.example .env
# Edit .env with DISCORD_BOT_TOKEN, DISCORD_ALERT_CHANNEL_ID, EBAY_CLIENT_ID, EBAY_CLIENT_SECRET
# Set MOCK_MODE=false when using live eBay credentials
```

4. **Run Locally:**

```bash
ebay-deal-finder init-db
ebay-deal-finder run
```

### 3. Run with Docker

The multi-stage `Dockerfile` builds the React frontend and bundles it into the Python image. `docker-compose.yml` defines both the Discord bot (`ebay-deal-finder`) and the local web dashboard (`ebay-deal-finder-ui`, bound strictly to `127.0.0.1:8000`) sharing `./data/deal_finder.db`:

```bash
# Zero-key dashboard demo in Docker (no .env required)
MOCK_MODE=true docker compose up --build ebay-deal-finder-ui
# Open http://127.0.0.1:8000

# Run both the Discord bot and local web dashboard with live credentials
cp .env.example .env
# Fill in your credentials in .env
docker compose up -d --build
docker compose logs -f
```

SQLite data is persisted on the host under `./data/deal_finder.db` using WAL mode.

---

## Discord Commands

| Command | Description |
|---|---|
| `/check <query> [zip_code] [radius_miles]` | Run a live one-off check showing comp stats, top Buy It Now deals, ending auctions with Max Recommended Bid, price-high tips, alternatives, and external marketplace links. |
| `/watch <query> [max_price] [condition] [priority] [zip_code] [radius_miles] [exclude]` | Save a recurring watch (`hot` 10m / `normal` 30m / `low` 120m BIN sweep + 30m auction discovery & 5m ending fast-poll). |
| `/list` | Show all active watches, target prices, priorities, and current default location. |
| `/unwatch <watch_id>` | Deactivate and stop alerts for a saved watch. |
| `/tune <watch_id> [max_price] [exclude_word] [priority] [zip_code] [radius_miles]` | Adjust thresholds, exclusions, polling priority, or pickup location on an existing watch. |
| `/location [zip_code] [radius_miles]` | View or update the default ZIP code (`42001`) and local-pickup radius (`20 mi`) used for shipping estimates and local-pickup matching. |
| `/import_comps <query> <prices> [condition]` | Seed manual sold comps (e.g., from Terapeak) as a comma-separated list of landed prices. |
| `/outcome <alert_id> <bought\|missed\|ignored\|overpriced> [note]` | Record what happened on a past alert to enrich your local ML training dataset. |

### Interactive Buttons on Every Alert

- **View on eBay** — opens the listing directly in your browser.
- **Good Deal / Bad Deal** — logs thumbs up/down feedback to `alert_feedback_log`.
- **Exclude Word** — opens a modal to add a negative keyword to that watch.
- **Snooze 24h** — suppresses re-alerts for that specific item for 24 hours.
- **Edit Max Price** — opens a modal to adjust the watch's landed max price cap.

---

## Example Discord Alert Output

```text
[CLOSING SOON (10-30m)] NA Miata hardtops — $1,425.00 landed
NA Miata OEM Hardtop Classic Red w/ Defrost & Latches (Paducah KY Local Pickup)

Landed Price:        $1,425.00 (base $1,425.00 + free ship)
Discount vs Median:  18.6% below $1,750.00 median
Max Recommended Bid: $1,575.00
Auction Status:      18m left | 6 bids | Stage: closing_soon
Verdict & Score:     GOOD (score 82/100) | Confidence: HIGH
Pickup / Seller:     Local Pickup (14.2 mi from 42001) | Seller miata_ky (100%, 95)

[ View on eBay ]  [ Good Deal ]  [ Bad Deal ]  [ Exclude Word ]  [ Snooze 24h ]  [ Edit Max Price ]
Alert #14 | Watch #2 | Alert-only: never auto-bids or auto-buys.
```

---

## Development & Testing

```bash
# Python: lint, format, strict mypy, and pytest with coverage (offline, zero API keys)
ruff check src tests
ruff format --check src tests
mypy src
pytest --cov=ebay_deal_finder --cov-report=term-missing

# Frontend: lint, TypeScript check, Vitest component tests, and production bundle
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

---

## License

MIT License — see [LICENSE](LICENSE).
