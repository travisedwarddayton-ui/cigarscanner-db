#!/usr/bin/env python3
"""Federate cigar_knowledge (CA ratings + forum culture) INTO the cigarscanner
master catalog — kills the two-catalog split brain.

cigarscanner (:6385, graph 'cigarscanner') is the SINGLE MASTER catalog: sole
owner of products, embeddings and taxonomy. cigar_knowledge (:6379) is demoted
to a culture/ratings SOURCE. We build a crosswalk Product.ca_id <-> Cigar.ca_id
(normalized brand+name) and copy CA score + tasting note onto the master so the
forum/ratings resolve to ONE catalog. No catalog rows are duplicated.

Idempotent. Run:  .venv/bin/python federate_to_master.py
"""
import re
import time

from falkordb import FalkorDB

CK = FalkorDB(host="127.0.0.1", port=6379).select_graph("cigar_knowledge")
MASTER = FalkorDB(host="127.0.0.1", port=6385).select_graph("cigarscanner")
PAGE = 5000  # under FalkorDB's 10k result-set cap


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def toks(s):
    return set(t for t in norm(s).split() if len(t) > 1)


def load_master_index():
    """norm_brand -> list of (pid, name_tokens). Brand+name token matching."""
    idx, off = {}, 0
    while True:
        rows = MASTER.query(
            "MATCH (p:Product) OPTIONAL MATCH (p)-[:MADE_BY]->(b:Brand) "
            f"RETURN p.ProductId, p.Name, b.Name SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        for pid, name, brand in rows:
            nb = norm(brand)
            # full token bag (brand+name) so brand words help when names are terse
            idx.setdefault(nb, []).append((pid, toks(brand) | toks(name)))
        off += len(rows)
    return idx


def best_match(cands, q_tokens):
    """Containment: fraction of a master product's tokens present in the CA
    name (CA names are long supersets of the Neptune product name). Tie-break
    toward the most specific master (most tokens matched)."""
    best, bs, bn = None, 0.0, 0
    for pid, t in cands:
        if not t:
            continue
        inter = len(t & q_tokens)
        s = inter / len(t)             # how fully the master name is covered
        if s > bs or (s == bs and inter > bn):
            bs, bn, best = s, inter, pid
    return best, bs


def main():
    t0 = time.time()
    midx = load_master_index()
    nprod = sum(len(v) for v in midx.values())
    print(f"[federate] master index: {nprod} products, {len(midx)} brands", flush=True)
    THRESH = 0.8

    matched, unmatched, off, total = 0, 0, 0, 0
    crosswalk = []  # {pid, ca_id, score, note}
    while True:
        rows = CK.query(
            "MATCH (c:Cigar) OPTIONAL MATCH (c)-[:MADE_BY]->(b:Brand) "
            "RETURN c.ca_id, c.name, b.name, c.score, c.tasting_note "
            f"SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        for ca_id, name, brand, score, note in rows:
            total += 1
            nb = norm(brand)
            # candidate brands: exact, or master-brand that is a sub/superset of CK brand
            cands = list(midx.get(nb, []))
            if not cands and nb:
                for mb, lst in midx.items():
                    if mb and (mb in nb or nb in mb):
                        cands.extend(lst)
            q = toks(brand) | toks(name)
            pid, j = best_match(cands, q)
            if pid is None or j < THRESH:
                unmatched += 1
                continue
            matched += 1
            crosswalk.append({"pid": pid, "ca_id": ca_id,
                              "score": score, "note": note})
        off += len(rows)
    print(f"[federate] CA cigars {total}: matched {matched} "
          f"({100*matched/max(total,1):.1f}%), unmatched {unmatched}", flush=True)

    # write crosswalk + CA ratings onto the MASTER products (idempotent)
    for i in range(0, len(crosswalk), 1000):
        MASTER.query(
            "UNWIND $rows AS r MATCH (p:Product {ProductId:r.pid}) "
            "SET p.ca_id=r.ca_id, p.ca_score=r.score, "
            "    p.ca_tasting_note=r.note, p.ck_linked=true",
            {"rows": crosswalk[i:i + 1000]})
    print(f"[federate] wrote crosswalk + CA ratings onto {len(crosswalk)} "
          f"master products in {time.time()-t0:.0f}s", flush=True)

    # governance marker in the catalog itself
    MASTER.query(
        "MERGE (c:Catalog {name:'cigarscanner'}) "
        "SET c.role='master', c.federated_source='cigar_knowledge', "
        "    c.ca_linked=$n", {"n": matched})
    print("[federate] cigarscanner marked role=master; cigar_knowledge is now a "
          "source (culture/ratings), not a catalog.", flush=True)


if __name__ == "__main__":
    main()
