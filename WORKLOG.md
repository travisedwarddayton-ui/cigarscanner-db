# cigarscanner-db — Work Log

A running record of what was built and why. Companion to `DESIGN.md` (architecture)
and `TAXONOMY.md` (the controlled vocabulary). Newest section last.

---

## Session 2026-06-29 — APK → connected cigar knowledge graph

### Objective (as it evolved through the session)
1. Download the Cigar Scanner APK and find its database.
2. Replicate the database locally.
3. Catalogue our datasets; embed the data into 4096-d **locally**; keep images
   connected to the rest of the data.
4. It must **all connect** into a rich cigar social experience — **no islands** —
   on a controlled **taxonomy**.
5. Run the vision model over the images; suggest improvements; suggest a vision
   (vLLM) taxonomy too.

### 1. Recon — where the database lives
- App: `com.ionicframework.cigarscanner238202` (Cigar Scanner, by The Cigar Lab
  Co. / Neptune Cigar). Pulled v34.1.1 APK from Aptoide, md5-verified.
- Capacitor + Angular hybrid → **no bundled DB**. Data is server-side.
- Reverse-engineered the API from the JS bundle:
  - Base `https://api.cigarscanner.com/api`, **guest access** — only an
    `X-Device-UUID` header (no auth / no EULA acceptance needed).
  - Catalogue browse: `POST cigars/powersearch?Skip=&Take=` body
    `{"Search":"","InLists":false,"InHumidors":false}` (empty Search = all).
    `x-total-count = 24,853` (4,981 lines + 19,872 products).
  - Detail: `GET cigars/products/{id}`, `GET cigars/lines/{id}`.
  - Facets: `POST cigars/powersearch/params` → 9 dimension tables.
  - Firebase RTDB present but **locked** (401); images on
    `images.neptunecigar.com` (no auth).

### 2. Local replica
- A prior run had already scraped 19,872 product detail JSONs → `data/products/`.
- Image mirror (`download_images.py`, resumable/throttled): **30,642 files**.
- FalkorDB on host **:6385** (browser UI :3010), graph `cigarscanner`,
  docker-compose (run via sudo docker).

### 3. Taxonomy graph — "no islands" (`build_taxonomy.py`, LangGraph)
Authoritative builder; **raw JSON is the source of truth**, the graph is derived
and rebuildable (RESET=1 wipes + rebuilds). Result (0 orphans, 351,593 rels):
- Backbone: `Brand(163) -PRODUCES-> Line(4,908) -HAS_VITOLA-> Product(19,872)`.
- Axes: Country(21), Wrapper(62), WrapperColor(7, ordinal), Strength(3, ordinal),
  Vitola(22), Format(4), RollingType(2), Tobacco(123, binder/filler, GROWN_IN
  Country).
- Flavor wheel from 66 community tags → 7 FlavorFamily / 29 FlavorNote +
  separate Body / ConstructionTrait / Sentiment axes. Wheel lives in
  `flavor_wheel.json` (domain vocab as **data, not code**).
- Image(31,372) connected via `(Product)-[:HAS_IMAGE]->(Image)`, identity =
  canonical URL path (one node per physical image).
- `(:Catalog)-[:HAS_DATASET]->(:Dataset)` registers every dataset (the in-graph
  catalogue) + `data/catalog.json`.
- **No-islands invariant**: verify enumerates EVERY label via `db.labels()` and
  fails loud on any orphan (caught + removed a hidden `Country_dim` island).

### 4. Embeddings — 4096-d, local (`embed_products.py`)
- All 19,872 products → 4096-d **Qwen3-Embedding-8B** (bf16), stored as `vecf32`
  on the Product node + FalkorDB cosine vector index.
- Semantic NN search proven: seed "Padron Series Cortico Natural" → nearest are
  its own Tin/Maduro variants (0.007–0.106) then sibling Padron Series.
- Embeddings live ON the nodes (same graph) = the connective tissue, not a
  separate store.

### 5. Vision pass — Qwen2.5-VL + the vLLM taxonomy (`vision_enrich.py`)
- vLLM taxonomy (TAXONOMY.md §7): vision is **evidence**, reuses existing axes
  (`SHOWS_SHADE→WrapperColor`, `SHOWS_SHAPE→Vitola`) + native axes (ImageType,
  Packaging, BandColor, BandMotif, VisualShade) + band-OCR `READS_BAND→Brand`
  identity + a caption. All connected to Image→Product (verified, 0 orphans).
- Phase B (`embed_captions.py`): embeds VL captions into a second shared 4096-d
  index → cross-modal "find cigars that look like this".
- Status: Phase A running over ~27,646 images @ ~0.45/s → ~17h (resumable).

### Lessons / decisions (mess-prevention)
- The shared `:8078` embed_service swap-thrashed (1/s, kept unloading the model)
  on a 20k batch → load the model **directly in-process** (~53/s stable).
- **FalkorDB caps result sets at 10,000 rows** → use shrinking-set/paginated
  loops; never assume a full return.
- FalkorDB `round()` takes no precision arg.
- One 24GB 4090 holds EITHER the 8B text embedder OR Qwen2.5-VL, not both → GPU
  phased: text first, vision second. Strong 2nd-card case (sharding → ~½ time).
- Superseded `graph_loader.py` + `enrich_graph.py` removed (one authoritative
  builder; overlapping loaders = drift = mess).

### ⚠️ OPS state to restore
To free the GPU for the VL run, **the entire cigar-aficionado-db crontab is
PAUSED** (17 lines; `*/10` auto_restore_vllm / run_sync / run_normalize kept
reloading the embedder → OOM). Original backed up at `ops/crontab.restore`.
**After the vision run, restore:** `crontab ops/crontab.restore`. Also restart
its embed_service if needed.

### Optimization TODO
- Dedup product-photo size variants (`prodimgl` large vs `prodimgo` original of
  the same shot) → roughly halves the ~17h vision run.
- Federate (no-islands, ecosystem-wide): join to cigar-aficionado-db ratings
  (CARating/CIRating + Brand+Name) and cigargeeks forum threads; join keys are
  designed in but not yet wired.

### Repo
Git initialized; commits `d3bf7b9` (graph + embeddings + vision) and `63fa2da`
(Phase B). Bulk data (images/products/DB) gitignored.

---

## Session 2026-06-29 (cont.) — UI, feed, images, one-master federation

- **UI (live :8088, cigar-aficionado-db webapp)**: added a **Flavors** discover tab
  (flavor wheel → cigars → detail with an SVG **flavor radar**, taxonomy chips,
  hero image, live Qwen-4096 "similar" rail) powered by the cigarscanner master
  via `webapp/cs.py`. Rebuilt the **Feed** into image-only **vLLM product posts**
  (hero image + VL caption), `/api/cs/feed`. Image mount `/csimg`.
- **Image linking**: confirmed every downloaded file is an Image node and every
  downloaded image is linked (0 orphans). `link_line_images.py` propagated the
  shared line-band to image-less siblings (+632) → **13,712/19,872 imaged (69%)**.
  Remaining 6,141 have NO source asset; only 19 are re-fetchable.
- **One master catalog (split-brain)**: no DB-replication split brain (both
  single masters). Logical fix: `cigarscanner` = SINGLE MASTER catalog;
  `cigar_knowledge` (20,083 CA cigars + 54k forum posts) demoted to a
  culture/ratings SOURCE. `federate_to_master.py` builds a Product.ca_id
  crosswalk + copies CA score/notes onto the master. String matching tops out
  ~5-10% (CA vs Neptune names diverge); kept high-precision (0.8 containment,
  1,083 confident links). HIGH-RECALL crosswalk = TODO via shared-space
  embedding entity-resolution (GPU pass after vision).
- TODO: re-point webapp Browse/Humidor to the master too (Feed/Flavors already
  on master); embedding-ER crosswalk; dedup vision size-variants.

---

## Session 2026-06-29 (cont.) — fused feed + embedding entity resolution

- **Fused social feed**: `import_social.py` linked 14,691 cigarscanner-social
  posts to master products by cigar_hint→name (~55% exact, same source). Feed
  rebuilt to ONE fused post = community photo + RICH taxonomy facts (brand,
  origin, strength, wrapper, vitola, ring, community+CA ratings, price, flavor) —
  the VL caption (deemed useless) dropped from the feed.
- **Embedding entity resolution** (`entity_resolution.py`): embeds CA cigars in
  the shared Qwen-4096 space, cosine-matches to the master product vector index.
  Cross-doc templates put true matches at 0.15–0.30, so pure cosine@0.15 only hit
  6.3%. HYBRID rule (cosine<0.15 OR cosine<0.30 + name-token containment≥0.5)
  raised CA coverage to **20.7%** catalog-wide, **~56% on the feed** (popular
  cigars are the rated ones). Candidates cached in data/ca_match.json (re-tunable
  via --apply-only, no re-embed). Precision spot-checked OK.
  Ceiling is natural: CA rates a different/overlapping set than Neptune sells.
