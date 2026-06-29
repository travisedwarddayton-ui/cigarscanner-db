#!/usr/bin/env python3
"""Fold the cigargeeks forum archive into the MASTER as a culture layer.

cigargeeks posts (26,969) only have ~1,482 clean brand edges, so we boost
coverage by scanning each post's text for the 163 master brand names and linking
(:CulturePost)-[:MENTIONS_BRAND]->(:Brand). The cigar detail page then shows
"from the forums" discussion for that brand. Idempotent.

Run:  .venv/bin/python import_culture.py
"""
import re
import time

from falkordb import FalkorDB

CK = FalkorDB(host="127.0.0.1", port=6379).select_graph("cigar_knowledge")
M = FalkorDB(host="127.0.0.1", port=6385).select_graph("cigarscanner")
PAGE = 5000


def main():
    t0 = time.time()
    # master brands -> compiled word-boundary patterns (skip very short names)
    brands = [r[0] for r in M.query("MATCH (b:Brand) RETURN b.Name").result_set]
    pats = []
    for b in brands:
        if b and len(b) >= 4:
            pats.append((b, re.compile(r"\b" + re.escape(b.lower()) + r"\b")))
    print(f"[culture] {len(pats)} master brands to scan for", flush=True)

    posts, links, off = [], [], 0
    while True:
        rows = CK.query(
            "MATCH (p:Post {source:'cigargeeks'}) OPTIONAL MATCH (p)-[:IN_THREAD]->(t:Thread) "
            "RETURN p.key, p.author, p.text, p.posted_at, p.ingested_at, t.title "
            f"SKIP {off} LIMIT {PAGE}").result_set
        if not rows:
            break
        for key, author, text, posted, ing, thread in rows:
            if not text or len(text) < 30:
                continue
            tl = text.lower()
            hit = [name for name, pat in pats if pat.search(tl)]
            if not hit:
                continue
            posts.append({"key": key, "author": author or "anon",
                          "text": text[:2000], "posted": posted or ing,
                          "thread": thread})
            for name in hit[:5]:  # cap brands per post
                links.append({"key": key, "brand": name})
        off += len(rows)
    print(f"[culture] {len(posts)} forum posts mention a master brand "
          f"({len(links)} post-brand links)", flush=True)

    for i in range(0, len(posts), 1000):
        M.query(
            "UNWIND $rows AS r MERGE (c:CulturePost {key:r.key}) "
            "SET c.author=r.author, c.text=r.text, c.posted_at=r.posted, "
            "    c.thread=r.thread, c.source='cigargeeks'",
            {"rows": posts[i:i + 1000]})
    for i in range(0, len(links), 2000):
        M.query(
            "UNWIND $rows AS r MATCH (c:CulturePost {key:r.key}), (b:Brand {Name:r.brand}) "
            "MERGE (c)-[:MENTIONS_BRAND]->(b)", {"rows": links[i:i + 2000]})
    print(f"[culture] imported in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
