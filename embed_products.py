#!/usr/bin/env python3
"""Embed every Product into a 4096-dim vector (Qwen3-Embedding-8B, local, bf16)
and store it on the node + a FalkorDB cosine vector index. The embedding is the
semantic connective tissue for discovery across the connected graph.

Loads the model DIRECTLY in-process (owns the GPU) — stable for a 20k-row batch,
unlike the shared swap-prone :8078 service. Resumable + idempotent: skips
products that already have an embedding (shrinking-set loop sidesteps FalkorDB's
10k result-set cap).

Run:  .venv/bin/python embed_products.py
"""
import os
import time

os.environ.setdefault("HF_HOME", "/mnt/projects/cache/huggingface")

import torch
from falkordb import FalkorDB
from sentence_transformers import SentenceTransformer

HOST = os.environ.get("FALKOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("FALKOR_PORT", "6385"))
GRAPH = os.environ.get("FALKOR_GRAPH", "cigarscanner")
MODEL = "Qwen/Qwen3-Embedding-8B"
DIM = 4096
SLICE = 5000          # pending pids per outer pass (under the 10k cap)
ENC_BATCH = 8         # encode micro-batch (24GB budget)
WRITE_BATCH = 256


def g():
    return FalkorDB(host=HOST, port=PORT).select_graph(GRAPH)


DOC_CYPHER = """
UNWIND $pids AS pid
MATCH (p:Product {ProductId:pid})
OPTIONAL MATCH (p)-[:IN_LINE]->(l:Line)
OPTIONAL MATCH (p)-[:MADE_BY]->(b:Brand)
OPTIONAL MATCH (p)-[:FROM_ORIGIN]->(c:Country)
OPTIONAL MATCH (p)-[:HAS_STRENGTH]->(s:Strength)
OPTIONAL MATCH (p)-[:HAS_WRAPPER]->(w:Wrapper)
OPTIONAL MATCH (p)-[:HAS_SHADE]->(sh:WrapperColor)
OPTIONAL MATCH (p)-[:HAS_SHAPE]->(v:Vitola)
OPTIONAL MATCH (p)-[:TASTES_OF]->(fn:FlavorNote)
WITH p, l, b, c, s, w, sh, v, collect(DISTINCT fn.name) AS flavors
RETURN p.ProductId,
  p.Name + ' | ' + coalesce(b.Name,'') + ' | ' + coalesce(l.Name,'') +
  ' | origin ' + coalesce(c.Name,'') + ' | ' + coalesce(s.Name,'') +
  ' | wrapper ' + coalesce(w.Name,'') + ' ' + coalesce(sh.Name,'') +
  ' | ' + coalesce(v.Name,'') +
  ' | flavors: ' + reduce(a='', x IN flavors | a + ' ' + x) +
  ' | ' + coalesce(left(p.Description,1200),'')
"""


def main():
    graph = g()
    try:
        graph.query("CREATE VECTOR INDEX FOR (p:Product) ON (p.embedding) "
                    f"OPTIONS {{dimension:{DIM}, similarityFunction:'cosine'}}")
    except Exception:
        pass
    total = graph.query("MATCH (p:Product) WHERE p.embedding IS NULL "
                        "RETURN count(p)").result_set[0][0]
    print(f"[embed] {total} products to embed (4096-d {MODEL})", flush=True)
    if not total:
        return

    t0 = time.time()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = SentenceTransformer(MODEL, device=dev,
                                model_kwargs={"torch_dtype": torch.bfloat16})
    model.max_seq_length = 1024
    print(f"[embed] model loaded {time.time()-t0:.0f}s device={dev}", flush=True)

    n, t1 = 0, time.time()
    while True:
        pend = graph.query("MATCH (p:Product) WHERE p.embedding IS NULL "
                           f"RETURN p.ProductId LIMIT {SLICE}").result_set
        if not pend:
            break
        pids = [r[0] for r in pend]
        docs = {r[0]: (r[1] or "cigar") for r in
                graph.query(DOC_CYPHER, {"pids": pids}).result_set}
        # sort by length -> uniform micro-batches, fewer padding OOM risks
        pids.sort(key=lambda p: len(docs.get(p, "")))
        buf = []
        for i in range(0, len(pids), ENC_BATCH):
            chunk = pids[i:i + ENC_BATCH]
            vecs = model.encode([docs[p] for p in chunk], batch_size=ENC_BATCH,
                                normalize_embeddings=True, convert_to_numpy=True,
                                show_progress_bar=False)
            buf.extend({"pid": p, "vec": v.astype("float32").tolist()}
                       for p, v in zip(chunk, vecs))
            if len(buf) >= WRITE_BATCH:
                graph.query("UNWIND $rows AS r MATCH (p:Product {ProductId:r.pid}) "
                            "SET p.embedding=vecf32(r.vec)", {"rows": buf})
                n += len(buf); buf = []
                print(f"[embed] {n}/{total}  {n/(time.time()-t1):.1f}/s", flush=True)
        if buf:
            graph.query("UNWIND $rows AS r MATCH (p:Product {ProductId:r.pid}) "
                        "SET p.embedding=vecf32(r.vec)", {"rows": buf})
            n += len(buf)
        if dev == "cuda":
            torch.cuda.empty_cache()
    print(f"[embed] done: {n} products in {time.time()-t1:.0f}s", flush=True)


if __name__ == "__main__":
    main()
