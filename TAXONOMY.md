# Cigar Taxonomy & Connection Model — "no islands"

The spine for a connected cigar social experience. Every entity classifies
against a **controlled vocabulary** (no free-text sprawl) and connects into a
**single graph** (no orphan nodes, no isolated datasets). Embeddings (4096-d,
local Qwen3-Embedding-8B) are the semantic connective tissue for discovery.

All terms below are GROUNDED in the scraped data (19,872 products) — none invented.

## 1. Entity backbone (what a cigar *is*)
    (:Brand {ManufacturerId, Name, Description})        163
      -[:PRODUCES]->
    (:Line {LineId, Name, MasterLine, BandHistory})     ~4,981
      -[:HAS_VITOLA]->
    (:Product {ProductId, Name, RingGauge, Length, prices, ratings, embedding})  19,872

## 2. Classification axes (controlled-vocabulary nodes; Product -[rel]-> term)
| Axis            | Node            | Card. | Relationship        | Notes |
|-----------------|-----------------|-------|---------------------|-------|
| Origin          | :Country        | 21    | :FROM_ORIGIN        | leaf origins map here too |
| Wrapper leaf    | :Wrapper        | 62    | :HAS_WRAPPER        | + Description |
| Binder leaf     | :Tobacco(binder)| 165   | :HAS_BINDER         | country/leaf |
| Filler leaf     | :Tobacco(filler)| 564*  | :HAS_FILLER         | blends (split on ',') |
| Shade           | :WrapperColor   | 7     | :HAS_SHADE          | ORDINAL claro→oscuro (rank 1-7) |
| Strength        | :Strength       | 3     | :HAS_STRENGTH       | ORDINAL Mild<Medium<Full (rank) |
| Vitola/shape    | :Vitola         | 21    | :HAS_SHAPE          | + RingGauge(58)/Length(12) ranges |
| Format          | :Format         | 4     | :HAS_FORMAT         | Section, e.g. Box-Pressed |
| Construction    | :RollingType    | 2     | :ROLLED_AS          | Handmade / Machine-made |
*Filler blends are normalized to component countries -> no per-blend explosion.

## 3. Flavor wheel (the social/tasting layer) — from 66 community tags, weighted
Tags arrive as {Tag, Weight}. Split into FOUR distinct axes (mess-prevention:
a flavor ≠ a defect ≠ a feeling):

    (:Product)-[:TASTES_OF {weight}]->(:FlavorNote)-[:IN_FAMILY]->(:FlavorFamily)

FlavorFamily → FlavorNotes (grounded subset of the 66):
- Sweet/Dessert : sweet, vanilla, creamy, honey, toffee, sugar, marshmallow, milky
- Nutty         : hazelnut, walnut
- Spice         : pepper, cinnamon, ginger, mint, herbal
- Earth/Wood    : earthy, toasty, mineral, grass, natural
- Coffee/Roast  : coffee, toasty
- Floral/Citrus : floral, aromatic, lemon, orange, apple
- Barrel        : bourbon, whiskey, rum, wine
Separate axes (NOT flavor):
- :ConstructionTrait  good construction|bad burn|good burn|bad construction|veiny|inconsistent|easy
- :Body (ordinal, ties to Strength) mild|mellow|medium|full bodied|strong|mild-to-medium|medium-to-strong
- :Sentiment/value    favorite|best|fantastic|excellent|decent | good price|pricey|everyday
Flavor wheel structure anchored on a recognized cigar flavor wheel; our 66
grounded terms map onto it (standard shape + real data).

## 4. Media (images stay connected — never islands)
    (:Product|:Line)-[:HAS_IMAGE]->(:Image {url, local_path, kind, w, h, downloaded})
Identity = canonical URL path (cache-buster query stripped) -> one node per
physical image; shared line-band images link to many products. `downloaded`
reconciled against a single image manifest (one source of truth, no drift).

## 5. Governance / "no islands" invariants (verified, fail-loud)
- Every Product -> Brand, Line, Country, Wrapper, Strength, Vitola (mandatory).
- Orphan count == 0 for EVERY label (Image, FlavorNote, Country, ... ).
- Every controlled term used by >=1 product (no dead vocab) or flagged as scale.
- (:Catalog)-[:HAS_DATASET]->(:Dataset) registers every dataset + lineage.
- Provenance on nodes: source, ingested_at, schema_version.

## 6. Cross-dataset federation (one cigar knowledge graph, not 4)
- cigar-aficionado-db ratings  : join on Brand+Name / CARating/CIRating.
- cigargeeks forum archive     : link threads -> Brand/Line (discussion).
- cigar-time companion venture : consumes this graph.
Federate as CONNECTED sources (link, don't duplicate). Embeddings enable
fuzzy cross-source matching where ids don't align.

## 7. Vision (vLLM) taxonomy — Qwen2.5-VL over the image mirror
Vision is EVIDENCE, never overwrites catalog truth. Every vision edge carries
{confidence, model:'Qwen2.5-VL', observed_at}. Agreement with the catalog
boosts trust; conflict raises a data-quality flag. Two kinds of axes:

A) REUSED axes — vision classifies into EXISTING controlled nodes (no parallel
   vocab → no islands; vision becomes a second source for the same terms):
   - (Image)-[:SHOWS_SHADE {conf}]->(:WrapperColor)   ordinal claro→oscuro
   - (Image)-[:SHOWS_SHAPE {conf}]->(:Vitola)
   - (Image)-[:SHOWS_FORMAT {conf}]->(:Format)
   - (Image)-[:SHOWS_TRAIT {conf}]->(:ConstructionTrait)  (veiny/toothy/cracked)

B) VISION-NATIVE axes — new controlled nodes (image-only signal):
   - :ImageType   {band_shot | single_stick | box_packaging | bundle |
                   lifestyle | label_art | comparison}
   - :Packaging   {cellophane | tube | box | bundle | jar | coffin | single}
   - :BandColor   {controlled color terms: red, gold, navy, black, cream...}
   - :BandMotif   {script | crest | animal | flag | portrait | geometric |
                   minimalist | ornate | foil | embossed}
   - :VisualShade {pristine | oily | toothy | plume | discolored}  (surface)

C) IDENTITY / QA (read band text, reconcile to catalog):
   - (Image)-[:READS_BAND {text, conf}]->(:Brand|:Line)  when OCR matches name
   - (Image)-[:CONFLICTS_WITH {reason}]->(:Product)        when it doesn't
     → surfaces wrong/placeholder/mislabeled images (data quality).

D) CROSS-MODAL (images stop being mere blobs):
   - (Image).caption  = one-line VL description
   - (Image).embedding = vecf32(4096) of the caption, SAME space as products
     → "find cigars that look like this" + image-grounded discovery in the one
     shared vector index. This is "images don't disconnect" at the semantic layer.

Build notes / improvements (apply the lessons from the text pass):
- Load Qwen2.5-VL DIRECTLY in-process; do NOT use the swap-prone :8078 service.
- Phase the GPU: text-embed (done) THEN vision — one model load each, no thrash.
- Run once per :Image node (shared line-bands already deduped → ~12.4k files,
  not 31k edges).
- Prioritise band_shot for identity/OCR; studio shots for shade/condition.
- The taxonomy above IS the VL JSON output schema (structured, not free text).
- Resumable/idempotent: skip images that already have a caption.
- 2nd 4090: VL (~18GB) + text-embed (~16GB) can't co-reside on one 24GB card —
  hence the sequential phases + reload stalls we hit. A 2nd card runs both
  concurrently AND shards the ~12.4k-image VL pass across two GPUs (~2x),
  turning a ~20-40 min vision run into ~10-20 min and removing swap thrash.

## Raw→derived contract (mess-prevention)
RAW (immutable): data/products/*.json, data/dimensions.json  = source of truth.
DERIVED (rebuildable): FalkorDB graph + vectors + image manifest.
Graph is disposable; rebuilt from raw by loaders. Never hand-edit the graph.
