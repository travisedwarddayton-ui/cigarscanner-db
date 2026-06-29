# cigarscanner.com full database scrape

Source: https://www.cigarscanner.com (Ionic/Angular app; backend `api.cigarscanner.com`).
Site is behind Cloudflare bot protection, so all calls are made from a real
headless Chromium (Playwright) that holds the CF clearance cookie. No login/auth
required — the API serves a guest UUID.

## API contract (reverse-engineered)
- List all products (paged):
  `POST https://api.cigarscanner.com/api/cigars/powersearch?Take=5000&Skip=N`
  body: `{"Search":"","InLists":false,"InHumidors":false}`
  Empty `Search` returns every row. Rows include 4,981 brand "lines" (ProductId=null)
  + 19,872 products. We keep the 19,872 products (matches site datasummary).
  NB: searching `*` only matches the literal asterisk in names (~36 rows), NOT all.
- Product detail: `GET /api/cigars/products/{ProductId}`  (~4.7KB rich JSON)
- Line detail:    `GET /api/cigars/lines/{LineId}`
- Filter facets:  `POST /api/cigars/powersearch/params` (shapes/origins/manufacturers/etc.)

## Data layout
- `data/index.jsonl`        one search-summary object per product (19,872 lines)
- `data/index_meta.json`    totals
- `data/products/{id}.json` full detail per product (resumable; one file each)
- `data/failures.jsonl`     ids that 404'd or exhausted retries
- `data/progress.json`      live progress counter
- `data/scrape.log`         scraper stdout

## Detail JSON top-level keys
ProductId, LineId, Name, Description, CanonicalUrl, AdUrl, ImageUrl, ImageUrlSmall,
RatingSummary, MinBoxQty, MaxBoxQty, Prices, PartnerPrices, NeptunePrices,
Attributes, AdditionalAttributes, Images, Tags, Shapes, BandHistory, RelatedLines, Aux ...

## Re-run / resume
    export NODE_PATH=$(npm root -g)/openclaw/node_modules
    node scripts/build_index.js      # rebuild the product index
    node scripts/detail_scraper.js   # resumes; skips already-saved files
