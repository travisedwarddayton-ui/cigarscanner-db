#!/usr/bin/env python3
"""Fuse the cigarscanner-social posts onto the MASTER catalog: each social post
(photo + author + text) is linked to the master Product it's about, by matching
its cigar_hint to the product name (same Neptune source -> high match rate).

Creates (:SocialPost)-[:ABOUT]->(:Product) in the master graph so the feed is a
single query returning social moment + rich product taxonomy. Idempotent.
Run:  .venv/bin/python import_social.py
"""
import re
import time

from falkordb import FalkorDB

CK = FalkorDB(host="127.0.0.1", port=6379).select_graph("cigar_knowledge")
M = FalkorDB(host="127.0.0.1", port=6385).select_graph("cigarscanner")
PAGE = 5000


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def build_index():
    exact, tok = {}, []  # norm(name)->pid ; [(pid, tokenset)]
    off = 0
    while True:
        rows = M.query(f"MATCH (p:Product) RETURN p.ProductId, p.Name "
                       f"SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        for pid, name in rows:
            n = norm(name)
            exact.setdefault(n, pid)
            tok.append((pid, set(n.split())))
        off += len(rows)
    return exact, tok


def main():
    t0 = time.time()
    exact, tok = build_index()
    print(f"[social] master index: {len(exact)} names", flush=True)

    def match(hint):
        h = norm(hint)
        if h in exact:
            return exact[h]
        ht = set(h.split())
        if not ht:
            return None
        best, bj = None, 0.0
        for pid, t in tok:
            if not t:
                continue
            j = len(t & ht) / len(t | ht)
            if j > bj:
                bj, best = j, pid
        return best if bj >= 0.6 else None

    posts, off, matched = [], 0, 0
    while True:
        rows = CK.query(
            "MATCH (p:Post) WHERE p.image IS NOT NULL AND p.image<>'' "
            "AND p.cigar_hint IS NOT NULL "
            "RETURN p.key, p.author, p.text, p.image, p.source, p.posted_at, "
            "p.ingested_at, p.likes, p.cigar_hint "
            f"SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        for k, author, text, image, source, posted, ing, likes, hint in rows:
            pid = match(hint)
            if pid is None:
                continue
            matched += 1
            posts.append({"key": k, "author": author, "text": text,
                          "image": image, "source": source,
                          "posted": posted or ing, "likes": likes,
                          "hint": hint, "pid": pid})
        off += len(rows)
    print(f"[social] image-posts with a product match: {matched}", flush=True)

    for i in range(0, len(posts), 1000):
        M.query(
            "UNWIND $rows AS r "
            "MERGE (s:SocialPost {key:r.key}) "
            "  SET s.author=r.author, s.text=r.text, s.image=r.image, "
            "      s.source=r.source, s.posted_at=r.posted, s.likes=r.likes, "
            "      s.cigar_hint=r.hint "
            "WITH s, r MATCH (p:Product {ProductId:r.pid}) "
            "MERGE (s)-[:ABOUT]->(p)", {"rows": posts[i:i + 1000]})
    print(f"[social] imported {len(posts)} (:SocialPost)-[:ABOUT]->(:Product) "
          f"in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
