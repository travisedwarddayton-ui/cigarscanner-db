# cigarscanner-db — local replica of the Cigar Scanner catalog

Goal: replicate the Cigar Scanner (Neptune Cigar) catalog **locally** as a
FalkorDB graph + local image mirror. Source app reverse-engineered from the
Android APK (`com.ionicframework.cigarscanner238202`).

## Source API contract (guest access, no auth — only `X-Device-UUID` header)
Base: `https://api.cigarscanner.com/api`
- `POST cigars/powersearch?Skip=&Take=`  body `{"Search":"","InLists":false,"InHumidors":false}`
  → full catalog rows. Empty Search = everything. x-total-count = 24,853
  (4,981 lines with ProductId=null + 19,872 products).
- `GET  cigars/products/{ProductId}`  → rich product detail (~4.7KB JSON).
- `GET  cigars/lines/{LineId}`         → line detail.
- `POST cigars/powersearch/params` body `{}` → 9 dimension/facet tables.
- Images: `//images.neptunecigar.com/...` (no auth). 21,826 distinct URLs.

## Local data (already scraped by prior run — 100% complete)
- `data/index.jsonl`         19,872 product search-summaries
- `data/products/{id}.json`  19,872 rich product detail files
- `data/dimensions.json`     powersearch/params (9 facet tables)
- `data/images/`             (TO BUILD) downloaded image mirror

## FalkorDB graph (host port 6385, browser UI :3010, graph name `cigarscanner`)
Nodes:
  Product {ProductId, LineId, Name, Description, ImageUrl, ImageUrlSmall,
           CanonicalUrl, SinglePriceMin/Max, BoxPriceMin/Max, MinBoxQty,
           MaxBoxQty, AvgRating, RatingCount}
  Line {LineId, Name}
  Manufacturer {Id, Name, Description}   Origin {Id, Name}
  Strength {Id, Name}                    Wrapper {Id, Name}
  WrapperColor {Id, Name}                Shape {Id, Name}
  Section/Origin/Length/RingGauge {Id, Name}   (from dimensions.json)
Relationships:
  (Product)-[:IN_LINE]->(Line)
  (Product)-[:MADE_BY]->(Manufacturer)
  (Product)-[:FROM_ORIGIN]->(Origin)
  (Product)-[:HAS_STRENGTH]->(Strength)
  (Product)-[:HAS_WRAPPER]->(Wrapper)
  (Product)-[:HAS_WRAPPER_COLOR]->(WrapperColor)
Mapping: Attributes.{Manufacturer,Strength,Origin,Wrapper,WrapperColor}ValueId
         → dimension node Id.

## Pipeline (LangGraph, idempotent MERGE, resumable)
  graph_loader.py:  load_dimensions → load_products(batched UNWIND) → verify
  download_images.py: resumable, throttled image mirror (skip existing).

## Status
- [x] APK reversed, contract documented
- [x] catalog data scraped (19,872 products) — prior run
- [x] dimensions.json fetched
- [x] FalkorDB up (docker-compose, port 6385)
- [x] image mirror — 12,388 files / 593MB (download_images.py); 255 stale 404s
- [x] TAXONOMY graph (build_taxonomy.py, LangGraph, 0 islands) — 19,872 Product,
      4,908 Line, 163 Brand + full controlled vocab (Country/Wrapper/Shade/
      Strength/Vitola/Format/RollingType/Tobacco) + flavor wheel (7 fam/29 notes,
      from flavor_wheel.json) + 31,372 Image. 351,593 rels. Verify enumerates
      ALL labels dynamically, fails loud on any orphan.
- [x] embeddings — all 19,872 products, 4096-d Qwen3-Embedding-8B (bf16, local,
      in-process — NOT the swap-prone :8078 service). FalkorDB cosine vector
      index live; semantic NN search proven. embed_products.py, resumable.
- [ ] VISION pass — Qwen2.5-VL over the 12.4k images per the vLLM taxonomy
      (TAXONOMY.md §7): reuse shade/vitola/format axes + vision-native axes +
      caption cross-modal embedding. Load VL directly; phase after text.
NOTE: stopped the shared :8078 embed_service (cigar-aficionado-db) to own the
GPU; restartable via its serve script when that project needs it.
SUPERSEDED: graph_loader.py + enrich_graph.py removed (build_taxonomy is authoritative).
