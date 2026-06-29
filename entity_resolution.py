#!/usr/bin/env python3
"""Embedding-based entity resolution: link cigar_knowledge (CA) cigars to master
products by cosine similarity in the SHARED Qwen3-Embedding-8B space — handles
the naming divergence that string matching (~5%) could not.

Embeds each CA cigar (brand|name|tasting_note) in the same 4096-d space as the
master product embeddings, queries the master vector index for the nearest
product, and writes the CA crosswalk (ca_id, score, tasting_note) onto the
matched master product when cosine distance < THRESHOLD. Saves all candidate
matches to data/ca_match.json so the threshold can be re-tuned without
re-embedding. Idempotent.

Run:  .venv/bin/python entity_resolution.py [--threshold 0.15] [--apply-only]
"""
import json
import os
import sys
import time

os.environ.setdefault("HF_HOME", "/mnt/projects/cache/huggingface")

import torch
from falkordb import FalkorDB
from sentence_transformers import SentenceTransformer

CK = FalkorDB(host="127.0.0.1", port=6379).select_graph("cigar_knowledge")
M = FalkorDB(host="127.0.0.1", port=6385).select_graph("cigarscanner")
MODEL = "Qwen/Qwen3-Embedding-8B"
PAGE = 5000
ENC_BATCH = 16
ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = ROOT + "/data/ca_match.json"


def embed_and_match():
    # pull all CA cigars (paginate past 10k cap)
    cigars, off = [], 0
    while True:
        rows = CK.query(
            "MATCH (c:Cigar) OPTIONAL MATCH (c)-[:MADE_BY]->(b:Brand) "
            "RETURN c.ca_id, c.name, b.name, c.score, c.tasting_note "
            f"SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        cigars.extend(rows)
        off += len(rows)
    print(f"[er] {len(cigars)} CA cigars to resolve", flush=True)

    model = SentenceTransformer(MODEL, device="cuda",
                                model_kwargs={"torch_dtype": torch.bfloat16})
    model.max_seq_length = 256
    print("[er] model loaded", flush=True)

    results, t0 = [], time.time()
    for i in range(0, len(cigars), ENC_BATCH):
        batch = cigars[i:i + ENC_BATCH]
        docs = [" | ".join(str(x) for x in (b[2], b[1], (b[4] or "")[:300]) if x)
                or "cigar" for b in batch]
        vecs = model.encode(docs, batch_size=ENC_BATCH, normalize_embeddings=True,
                            convert_to_numpy=True, show_progress_bar=False)
        for b, v in zip(batch, vecs):
            nn = M.query(
                "CALL db.idx.vector.queryNodes('Product','embedding',1,vecf32($v)) "
                "YIELD node, score RETURN node.ProductId, node.Name, score",
                {"v": v.astype("float32").tolist()}).result_set
            if not nn:
                continue
            pid, pname, dist = nn[0]
            results.append({"ca_id": b[0], "ca_name": b[1], "score": b[3],
                            "note": b[4], "pid": pid, "prod_name": pname,
                            "dist": float(dist)})
        if i and i % 2000 == 0:
            print(f"[er] {i}/{len(cigars)}  {i/(time.time()-t0):.0f}/s", flush=True)
    json.dump(results, open(CACHE, "w"))
    print(f"[er] matched candidates: {len(results)} -> {CACHE} "
          f"({time.time()-t0:.0f}s)", flush=True)
    return results


def histogram(results):
    buckets = [0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 2.0]
    counts = [0] * (len(buckets) - 1)
    for r in results:
        for j in range(len(buckets) - 1):
            if buckets[j] <= r["dist"] < buckets[j + 1]:
                counts[j] += 1
                break
    print("[er] cosine-distance histogram (CA cigar -> nearest master product):")
    for j in range(len(buckets) - 1):
        print(f"      {buckets[j]:.2f}-{buckets[j+1]:.2f}: {counts[j]}")


def _norm_tokens(s):
    import re
    s = re.sub(r"[^a-z0-9]+", " ", (s or "").lower())
    return set(t for t in s.split() if len(t) > 1)


def _accept(r, threshold):
    """Hybrid: very-close cosine, OR looser cosine confirmed by name overlap.
    Filters semantic-but-wrong neighbours in the 0.15-0.30 band."""
    if r["dist"] < threshold:
        return True
    if r["dist"] < 0.30:
        a, b = _norm_tokens(r.get("ca_name")), _norm_tokens(r.get("prod_name"))
        if a and b:
            contain = len(a & b) / min(len(a), len(b))
            return contain >= 0.5
    return False


def apply(results, threshold):
    # best (lowest-distance) accepted CA match per master product
    best = {}
    for r in results:
        if not _accept(r, threshold):
            continue
        cur = best.get(r["pid"])
        if cur is None or r["dist"] < cur["dist"]:
            best[r["pid"]] = r
    rows = [{"pid": pid, "ca_id": r["ca_id"], "score": r["score"],
             "note": r["note"]} for pid, r in best.items()]
    for i in range(0, len(rows), 1000):
        M.query(
            "UNWIND $rows AS r MATCH (p:Product {ProductId:r.pid}) "
            "SET p.ca_id=r.ca_id, p.ca_score=r.score, "
            "    p.ca_tasting_note=r.note, p.ck_linked=true",
            {"rows": rows[i:i + 1000]})
    total = M.query("MATCH (p:Product) RETURN count(p)").result_set[0][0]
    linked = M.query("MATCH (p:Product) WHERE p.ca_id IS NOT NULL "
                     "RETURN count(p)").result_set[0][0]
    print(f"[er] applied threshold {threshold}: {len(rows)} products linked this "
          f"pass; {linked}/{total} master products now have CA data "
          f"({100*linked/total:.1f}%)", flush=True)


def main():
    threshold = 0.15
    if "--threshold" in sys.argv:
        threshold = float(sys.argv[sys.argv.index("--threshold") + 1])
    if "--apply-only" in sys.argv and os.path.exists(CACHE):
        results = json.load(open(CACHE))
    else:
        results = embed_and_match()
    histogram(results)
    apply(results, threshold)


if __name__ == "__main__":
    main()
