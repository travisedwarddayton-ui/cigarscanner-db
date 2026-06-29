#!/usr/bin/env python3
"""Authoritative builder for the connected cigar taxonomy graph (FalkorDB).

Rebuilds the whole graph from the immutable raw zone (data/products/*.json +
dimensions.json + flavor_wheel.json). Structural only — embeddings are a
separate resumable step (embed_products.py). See TAXONOMY.md.

Pipeline (LangGraph):
  reset -> scaffold_vocab -> load_entities -> load_flavors -> link_images
        -> catalog -> verify_no_islands

Idempotent (MERGE) and safe to re-run; RESET=1 (default) wipes the derived
graph first for a clean rebuild (raw zone is the source of truth).
Run:  .venv/bin/python build_taxonomy.py
"""
import glob
import json
import os
from typing import TypedDict
from urllib.parse import urlsplit

from falkordb import FalkorDB
from langgraph.graph import StateGraph, START, END

HOST = os.environ.get("FALKOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("FALKOR_PORT", "6385"))
GRAPH = os.environ.get("FALKOR_GRAPH", "cigarscanner")
RESET = os.environ.get("RESET", "1") == "1"
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = ROOT + "/data"
IMGDIR = DATA + "/images"
SRC = "api.cigarscanner.com"
BATCH = 300


def g():
    return FalkorDB(host=HOST, port=PORT).select_graph(GRAPH)


class S(TypedDict):
    entities: int
    flavors: int
    images: int


def q(graph, cy, params=None):
    return graph.query(cy, params or {})


# --------------------------------------------------------------- reset
def reset(state: S) -> S:
    graph = g()
    if RESET:
        try:
            graph.query("MATCH (n) DETACH DELETE n")
        except Exception:
            pass
        print("[reset] graph cleared (rebuilding from raw zone)")
    for lbl, key in [("Product", "ProductId"), ("Line", "LineId"),
                     ("Brand", "Id"), ("Country", "Name"), ("Wrapper", "Id"),
                     ("WrapperColor", "Id"), ("Strength", "Id"),
                     ("Vitola", "Name"), ("Format", "Name"),
                     ("RollingType", "Name"), ("Tobacco", "name"),
                     ("FlavorNote", "name"), ("FlavorFamily", "name"),
                     ("ConstructionTrait", "name"), ("Sentiment", "name"),
                     ("Image", "url")]:
        try:
            graph.query(f"CREATE INDEX FOR (n:{lbl}) ON (n.{key})")
        except Exception:
            pass
    return state


# --------------------------------------------------------------- vocab
def scaffold_vocab(state: S) -> S:
    graph = g()
    dims = json.load(open(f"{DATA}/dimensions.json"))
    fw = json.load(open(f"{ROOT}/flavor_wheel.json"))

    def merge_dim(table, label, rank_order=None):
        rows = []
        for r in dims.get(table, []):
            if isinstance(r, dict):
                name = r.get("Name")
                rows.append({"Id": r["Id"], "Name": name,
                             "rank": (rank_order.index(name) + 1)
                             if rank_order and name in rank_order else None})
            else:
                rows.append({"Id": r, "Name": str(r), "rank": None})
        if rows:
            q(graph, f"UNWIND $rows AS r MERGE (x:{label} {{Id:r.Id}}) "
                     f"SET x.Name=r.Name, x.rank=r.rank", {"rows": rows})
        return len(rows)

    merge_dim("Manufacturers", "Brand")
    merge_dim("Wrappers", "Wrapper")
    merge_dim("WrapperColors", "WrapperColor", fw["ordinal_shade"])
    merge_dim("Strengths", "Strength", fw["ordinal_strength"])
    merge_dim("Shapes", "Vitola")
    merge_dim("Sections", "Format")
    # Countries as canonical-by-name (origin + tobacco origins share these)
    countries = [{"Name": r["Name"]} for r in dims.get("Origins", [])
                 if isinstance(r, dict)]
    q(graph, "UNWIND $rows AS r MERGE (:Country {Name:r.Name})", {"rows": countries})

    # Flavor wheel (data-driven)
    fam_rows, note_rows = [], []
    for fam, notes in fw["flavor_families"].items():
        fam_rows.append({"name": fam})
        for n in notes:
            note_rows.append({"name": n, "fam": fam})
    q(graph, "UNWIND $r AS x MERGE (:FlavorFamily {name:x.name})", {"r": fam_rows})
    q(graph, "UNWIND $r AS x MERGE (n:FlavorNote {name:x.name}) "
             "WITH n,x MATCH (f:FlavorFamily {name:x.fam}) "
             "MERGE (n)-[:IN_FAMILY]->(f)", {"r": note_rows})
    q(graph, "UNWIND $r AS x MERGE (:ConstructionTrait {name:x})",
      {"r": fw["construction"]})
    q(graph, "UNWIND $r AS x MERGE (:Sentiment {name:x})", {"r": fw["sentiment"]})
    print(f"[vocab] scaffolded brands/origins/wrappers/shades/strengths/vitolas"
          f"/formats + flavor wheel ({len(fam_rows)} families, "
          f"{len(note_rows)} notes)")
    return state


# --------------------------------------------------------------- entities
def _norm(u):
    if not u:
        return None, None
    full = "https:" + u if u.startswith("//") else u
    return full, urlsplit(full).path.lstrip("/")


_ORIGIN_BY_ID = {}  # OriginValueId -> country name (loaded in load_entities)


def _row(d):
    a = d.get("Attributes") or {}
    return {
        "pid": d.get("ProductId"), "lid": d.get("LineId"),
        "name": (d.get("Name") or "").strip(),
        "desc": d.get("Description"),
        "line": (a.get("LineName") or d.get("LineName") or "").strip(),
        "master": a.get("MasterLine"),
        "rg": a.get("RingGauge"), "len": a.get("Length"),
        "ca": a.get("CARating"), "ci": a.get("CIRating"),
        "manu": a.get("ManufacturerValueId"),
        "origin_name": _ORIGIN_BY_ID.get(a.get("OriginValueId")),
        "strength": a.get("StrengthValueId"),
        "wrapper": a.get("WrapperValueId"),
        "shade": a.get("WrapperColorValueId"),
        "vitola": (a.get("Shape") or "").strip() or None,
        "fmt": (a.get("Section") or "").strip() or None,
        "rolling": (a.get("RollingType") or "").strip() or None,
        "binder": [s.strip() for s in (a.get("Binder") or "").split(",") if s.strip()],
        "filler": [s.strip() for s in (a.get("Filler") or "").split(",") if s.strip()],
        "sp_min": (d.get("Prices") or {}).get("SinglePriceMin"),
        "bx_min": (d.get("Prices") or {}).get("BoxPriceMin"),
        "avg": (d.get("RatingSummary") or {}).get("AverageRating"),
        "rc": (d.get("RatingSummary") or {}).get("RatingCount"),
    }


def _flush_entities(graph, rows):
    q(graph, """
      UNWIND $rows AS r
      MERGE (p:Product {ProductId:r.pid})
        SET p.Name=r.name, p.Description=r.desc, p.RingGauge=r.rg, p.Length=r.len,
            p.SinglePriceMin=r.sp_min, p.BoxPriceMin=r.bx_min,
            p.AvgRating=r.avg, p.RatingCount=r.rc, p.CARating=r.ca, p.CIRating=r.ci,
            p.source=$src, p.schema_version=1
      FOREACH (_ IN CASE WHEN r.lid IS NULL THEN [] ELSE [1] END |
        MERGE (l:Line {LineId:r.lid})
          SET l.Name=CASE WHEN r.line<>'' THEN r.line ELSE l.Name END,
              l.MasterLine=r.master
        MERGE (p)-[:IN_LINE]->(l))
    """, {"rows": rows, "src": SRC})
    # axis links by ValueId -> dimension node
    for key, label, rel in [("manu", "Brand", "MADE_BY"),
                            ("strength", "Strength", "HAS_STRENGTH"),
                            ("wrapper", "Wrapper", "HAS_WRAPPER"),
                            ("shade", "WrapperColor", "HAS_SHADE")]:
        q(graph, f"""UNWIND $rows AS r WITH r WHERE r.{key} IS NOT NULL
            MATCH (p:Product {{ProductId:r.pid}}), (d:{label} {{Id:r.{key}}})
            MERGE (p)-[:{rel}]->(d)""", {"rows": rows})
    # origin -> canonical Country by name (resolved in Python, no bridge node)
    q(graph, """UNWIND $rows AS r WITH r WHERE r.origin_name IS NOT NULL
        MATCH (p:Product {ProductId:r.pid}), (c:Country {Name:r.origin_name})
        MERGE (p)-[:FROM_ORIGIN]->(c)""", {"rows": rows})
    # vitola / format / rolling / line->brand by text
    q(graph, """UNWIND $rows AS r WITH r WHERE r.vitola IS NOT NULL
        MATCH (p:Product {ProductId:r.pid}) MERGE (v:Vitola {Name:r.vitola})
        MERGE (p)-[:HAS_SHAPE]->(v)""", {"rows": rows})
    q(graph, """UNWIND $rows AS r WITH r WHERE r.fmt IS NOT NULL
        MATCH (p:Product {ProductId:r.pid}) MERGE (f:Format {Name:r.fmt})
        MERGE (p)-[:HAS_FORMAT]->(f)""", {"rows": rows})
    q(graph, """UNWIND $rows AS r WITH r WHERE r.rolling IS NOT NULL
        MATCH (p:Product {ProductId:r.pid}) MERGE (rt:RollingType {Name:r.rolling})
        MERGE (p)-[:ROLLED_AS]->(rt)""", {"rows": rows})
    q(graph, """UNWIND $rows AS r WITH r WHERE r.manu IS NOT NULL AND r.lid IS NOT NULL
        MATCH (l:Line {LineId:r.lid}), (b:Brand {Id:r.manu})
        MERGE (b)-[:PRODUCES]->(l)""", {"rows": rows})
    # binder / filler tobacco leaves (+ connect to Country if name matches)
    for key, rel in [("binder", "HAS_BINDER"), ("filler", "HAS_FILLER")]:
        q(graph, f"""UNWIND $rows AS r UNWIND r.{key} AS t
            MATCH (p:Product {{ProductId:r.pid}})
            MERGE (tb:Tobacco {{name:t}})
            MERGE (p)-[:{rel}]->(tb)
            WITH tb, t OPTIONAL MATCH (c:Country {{Name:t}})
            FOREACH (_ IN CASE WHEN c IS NULL THEN [] ELSE [1] END |
              MERGE (tb)-[:GROWN_IN]->(c))""", {"rows": rows})


def load_entities(state: S) -> S:
    graph = g()
    dims = json.load(open(f"{DATA}/dimensions.json"))
    _ORIGIN_BY_ID.update({r["Id"]: r["Name"] for r in dims.get("Origins", [])
                          if isinstance(r, dict)})
    files = sorted(glob.glob(f"{DATA}/products/*.json"))
    batch, n = [], 0
    for f in files:
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if d.get("ProductId") is None:
            continue
        batch.append(_row(d))
        if len(batch) >= BATCH:
            _flush_entities(graph, batch); n += len(batch); batch = []
            if n % 3000 == 0:
                print(f"[entities] {n}/{len(files)}")
    if batch:
        _flush_entities(graph, batch); n += len(batch)
    state["entities"] = n
    print(f"[entities] {n} products + brand/line/origin/wrapper/shade/strength"
          f"/vitola/format/tobacco links")
    return state


# --------------------------------------------------------------- flavors
def load_flavors(state: S) -> S:
    graph = g()
    fw = json.load(open(f"{ROOT}/flavor_wheel.json"))
    flavor_terms = {t for notes in fw["flavor_families"].values() for t in notes}
    constr = set(fw["construction"]); sent = set(fw["sentiment"])
    body = fw["body_scale"]
    rows = []
    for f in glob.glob(f"{DATA}/products/*.json"):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        pid = d.get("ProductId")
        if pid is None:
            continue
        seen = {}
        for t in (d.get("Tags") or []):
            if not isinstance(t, dict):
                continue
            tag, w = t.get("Tag"), t.get("Weight") or 0
            if not tag:
                continue
            # keep max weight per (pid, tag)
            if w > seen.get(tag, -1):
                seen[tag] = w
        for tag, w in seen.items():
            if tag in flavor_terms:
                rows.append({"pid": pid, "t": tag, "w": w, "k": "flavor"})
            elif tag in constr:
                rows.append({"pid": pid, "t": tag, "w": w, "k": "constr"})
            elif tag in body:
                rows.append({"pid": pid, "t": tag, "w": w, "k": "body", "rank": body[tag]})
            elif tag in sent:
                rows.append({"pid": pid, "t": tag, "w": w, "k": "sent"})
    n = 0
    for i in range(0, len(rows), 2000):
        b = rows[i:i + 2000]
        q(graph, """UNWIND $r AS x WITH x WHERE x.k='flavor'
            MATCH (p:Product {ProductId:x.pid}), (n:FlavorNote {name:x.t})
            MERGE (p)-[r:TASTES_OF]->(n) SET r.weight=x.w""", {"r": b})
        q(graph, """UNWIND $r AS x WITH x WHERE x.k='constr'
            MATCH (p:Product {ProductId:x.pid}), (c:ConstructionTrait {name:x.t})
            MERGE (p)-[r:HAS_TRAIT]->(c) SET r.weight=x.w""", {"r": b})
        q(graph, """UNWIND $r AS x WITH x WHERE x.k='sent'
            MATCH (p:Product {ProductId:x.pid}), (s:Sentiment {name:x.t})
            MERGE (p)-[r:RATED]->(s) SET r.weight=x.w""", {"r": b})
        q(graph, """UNWIND $r AS x WITH x WHERE x.k='body'
            MATCH (p:Product {ProductId:x.pid}) MERGE (bd:Body {name:x.t})
            SET bd.rank=x.rank MERGE (p)-[r:HAS_BODY]->(bd) SET r.weight=x.w""",
          {"r": b})
        n += len(b)
    state["flavors"] = n
    print(f"[flavors] {n} weighted flavor/construction/sentiment/body edges")
    return state


# --------------------------------------------------------------- images
def link_images(state: S) -> S:
    graph = g()
    rows, n = [], 0
    for f in glob.glob(f"{DATA}/products/*.json"):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        pid = d.get("ProductId")
        if pid is None:
            continue
        seen = set()
        for key, kind in (("ImageUrl", "line_band"), ("ImageUrlSmall", "line_band_sm"),
                          ("ImageOfSingleUrl", "single")):
            full, path = _norm(d.get(key))
            if path and path not in seen:
                seen.add(path)
                rows.append({"pid": pid, "path": path, "kind": kind, "w": None, "h": None,
                             "have": os.path.exists(f"{IMGDIR}/{path}")})
        for im in (d.get("Images") or []):
            full, path = _norm(im.get("ImageUrl"))
            if path and path not in seen:
                seen.add(path)
                rows.append({"pid": pid, "path": path, "kind": "product_photo",
                             "w": im.get("Width"), "h": im.get("Height"),
                             "have": os.path.exists(f"{IMGDIR}/{path}")})
        if len(rows) >= 1000:
            n += _flush_img(graph, rows); rows = []
    if rows:
        n += _flush_img(graph, rows)
    state["images"] = n
    print(f"[images] {n} (Product)-[:HAS_IMAGE]->(Image) edges "
          f"(identity = canonical path, one node per physical image)")
    return state


def _flush_img(graph, rows):
    # identity by canonical path (cache-buster stripped) -> no duplicate nodes
    q(graph, """UNWIND $rows AS r
        MATCH (p:Product {ProductId:r.pid})
        MERGE (i:Image {url:r.path})
          SET i.local_path=r.path, i.kind=r.kind, i.width=r.w, i.height=r.h,
              i.downloaded=r.have
        MERGE (p)-[:HAS_IMAGE]->(i)""", {"rows": rows})
    return len(rows)


# --------------------------------------------------------------- catalog
def catalog(state: S) -> S:
    graph = g()

    def c(cy):
        return q(graph, cy).result_set[0][0]

    sets = [
        {"name": "products", "count": c("MATCH (p:Product) RETURN count(p)"),
         "path": "data/products/*.json"},
        {"name": "lines", "count": c("MATCH (l:Line) RETURN count(l)"), "path": "(derived)"},
        {"name": "brands", "count": c("MATCH (b:Brand) RETURN count(b)"), "path": "dimensions.json"},
        {"name": "taxonomy", "count": c(
            "MATCH (n) WHERE n:Country OR n:Wrapper OR n:WrapperColor OR n:Strength "
            "OR n:Vitola OR n:Format OR n:RollingType OR n:Tobacco OR n:FlavorFamily "
            "OR n:FlavorNote OR n:ConstructionTrait OR n:Sentiment OR n:Body "
            "RETURN count(n)"), "path": "flavor_wheel.json + dimensions.json"},
        {"name": "images", "count": c("MATCH (i:Image) RETURN count(i)"), "path": "data/images/"},
        {"name": "embeddings", "count": c(
            "MATCH (p:Product) WHERE p.embedding IS NOT NULL RETURN count(p)"),
         "path": "Qwen3-Embedding-8B vecf32(4096)"},
    ]
    q(graph, "MERGE (:Catalog {name:'cigarscanner'})")
    for s in sets:
        q(graph, """MATCH (c:Catalog {name:'cigarscanner'})
            MERGE (d:Dataset {name:$name}) SET d.count=$count, d.path=$path
            MERGE (c)-[:HAS_DATASET]->(d)""", s)
    json.dump({"catalog": "cigarscanner", "datasets": sets},
              open(f"{DATA}/catalog.json", "w"), indent=2)
    print(f"[catalog] {len(sets)} datasets -> :Catalog + data/catalog.json")
    return state


# --------------------------------------------------------------- verify
def verify_no_islands(state: S) -> S:
    graph = g()
    # enumerate EVERY label dynamically -> the invariant can't miss one.
    labels = [r[0] for r in q(graph, "CALL db.labels()").result_set]
    # :Catalog is the root registry (intentionally only outbound); skip ghosts.
    print("\n=== VERIFY: no islands (all labels) ===")
    total_orphans = 0
    for lbl in sorted(labels):
        cnt = q(graph, f"MATCH (n:{lbl}) RETURN count(n)").result_set[0][0]
        if cnt == 0:
            continue  # stale empty label (schema ghost), not data
        orph = q(graph, f"MATCH (n:{lbl}) WHERE NOT (n)--() RETURN count(n)"
                 ).result_set[0][0]
        if lbl == "Catalog":
            orph = 0
        total_orphans += orph
        flag = "  <-- ORPHANS!" if orph else ""
        print(f"  {lbl:18} {cnt:7}   orphans={orph}{flag}")
    rels = q(graph, "MATCH ()-[r]->() RETURN count(r)").result_set[0][0]
    print(f"\nTOTAL ORPHANS: {total_orphans}  (target 0 = no islands)")
    print(f"relationships: {rels}")
    if total_orphans:
        raise SystemExit(f"NO-ISLANDS INVARIANT FAILED: {total_orphans} orphans")
    return state


def build():
    sg = StateGraph(S)
    for name, fn in (("reset", reset), ("scaffold_vocab", scaffold_vocab),
                     ("load_entities", load_entities), ("load_flavors", load_flavors),
                     ("link_images", link_images), ("catalog", catalog),
                     ("verify_no_islands", verify_no_islands)):
        sg.add_node(name, fn)
    seq = ["reset", "scaffold_vocab", "load_entities", "load_flavors",
           "link_images", "catalog", "verify_no_islands"]
    sg.add_edge(START, seq[0])
    for a, b in zip(seq, seq[1:]):
        sg.add_edge(a, b)
    sg.add_edge(seq[-1], END)
    return sg.compile()


if __name__ == "__main__":
    build().invoke({"entities": 0, "flavors": 0, "images": 0})
