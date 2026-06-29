#!/usr/bin/env python3
"""Phase B of the vision pass: embed each VL image caption into the SAME 4096-d
space as the product embeddings (Qwen3-Embedding-8B) and store it on the :Image
node + a cosine vector index. This makes images first-class in the shared
discovery index — cross-modal "find cigars that look like this".

Run AFTER vision_enrich.py (needs captions) and after the text model is free
(it can't co-reside with Qwen2.5-VL on one 24GB card). Resumable/idempotent:
only embeds Image nodes that have a non-empty caption and no caption_embedding.

Run:  .venv/bin/python embed_captions.py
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
SLICE = 5000
ENC_BATCH = 16


def g():
    return FalkorDB(host=HOST, port=PORT).select_graph(GRAPH)


def main():
    graph = g()
    try:
        graph.query("CREATE VECTOR INDEX FOR (i:Image) ON (i.caption_embedding) "
                    f"OPTIONS {{dimension:{DIM}, similarityFunction:'cosine'}}")
    except Exception:
        pass
    total = graph.query(
        "MATCH (i:Image) WHERE i.caption IS NOT NULL AND i.caption<>'' "
        "AND i.caption_embedding IS NULL RETURN count(i)").result_set[0][0]
    print(f"[capemb] {total} captions to embed (4096-d {MODEL})", flush=True)
    if not total:
        return
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = SentenceTransformer(MODEL, device=dev,
                                model_kwargs={"torch_dtype": torch.bfloat16})
    model.max_seq_length = 256
    n, t0 = 0, time.time()
    while True:
        pend = graph.query(
            "MATCH (i:Image) WHERE i.caption IS NOT NULL AND i.caption<>'' "
            f"AND i.caption_embedding IS NULL RETURN i.url, i.caption LIMIT {SLICE}"
        ).result_set
        if not pend:
            break
        for i in range(0, len(pend), ENC_BATCH):
            chunk = pend[i:i + ENC_BATCH]
            vecs = model.encode([r[1] for r in chunk], batch_size=ENC_BATCH,
                                normalize_embeddings=True, convert_to_numpy=True,
                                show_progress_bar=False)
            graph.query("UNWIND $rows AS r MATCH (i:Image {url:r.u}) "
                        "SET i.caption_embedding=vecf32(r.v)",
                        {"rows": [{"u": r[0], "v": v.astype("float32").tolist()}
                                  for r, v in zip(chunk, vecs)]})
            n += len(chunk)
            if n % 500 < ENC_BATCH:
                print(f"[capemb] {n}/{total}  {n/(time.time()-t0):.1f}/s", flush=True)
        if dev == "cuda":
            torch.cuda.empty_cache()
    print(f"[capemb] done: {n} in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
