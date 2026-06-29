#!/usr/bin/env python3
"""Maximise image coverage: link every image-less Product to a downloaded image
shared by a sibling in the same Line (cigars in a line share the band photo).
Also links any product to its line-band even when only the line carries it.

Graph-based (no filename guessing); idempotent MERGE. Run after build_taxonomy
+ download_images.  .venv/bin/python link_line_images.py
"""
from falkordb import FalkorDB

G = FalkorDB(host="127.0.0.1", port=6385).select_graph("cigarscanner")


def count(q):
    return G.query(q).result_set[0][0]


def main():
    before = count("MATCH (p:Product)-[:HAS_IMAGE]->(:Image{downloaded:true}) "
                   "RETURN count(DISTINCT p)")
    print(f"[link] products with a downloaded image (before): {before}")

    # find (image-less product -> best sibling image url); return strings only
    pairs = G.query(
        """
        MATCH (p:Product) WHERE NOT (p)-[:HAS_IMAGE]->(:Image {downloaded:true})
        MATCH (p)-[:IN_LINE]->(:Line)<-[:IN_LINE]-(sib:Product)
              -[:HAS_IMAGE]->(i:Image {downloaded:true})
        WITH p.ProductId AS pid, i.url AS url,
             CASE i.kind WHEN 'line_band' THEN 0 WHEN 'single' THEN 1 ELSE 2 END AS rank
        ORDER BY rank
        RETURN pid, collect(url)[0] AS url
        """).result_set
    rows = [{"pid": r[0], "url": r[1]} for r in pairs if r[1]]
    for i in range(0, len(rows), 1000):
        G.query(
            "UNWIND $rows AS r MATCH (p:Product {ProductId:r.pid}), "
            "(i:Image {url:r.url}) MERGE (p)-[rel:HAS_IMAGE]->(i) "
            "SET rel.via='line_sibling'", {"rows": rows[i:i + 1000]})
    print(f"[link] linked {len(rows)} image-less products to a line-sibling image")

    after = count("MATCH (p:Product)-[:HAS_IMAGE]->(:Image{downloaded:true}) "
                  "RETURN count(DISTINCT p)")
    still = count("MATCH (p:Product) WHERE NOT (p)-[:HAS_IMAGE]->(:Image{downloaded:true}) "
                  "RETURN count(p)")
    print(f"[link] after sibling-linking: {after} products imaged "
          f"(+{after-before}); {still} still without a downloaded image")
    # why the rest have none: their whole line has no downloaded image
    no_line_img = count(
        "MATCH (p:Product) WHERE NOT (p)-[:HAS_IMAGE]->(:Image{downloaded:true}) "
        "AND NOT (p)-[:IN_LINE]->(:Line)<-[:IN_LINE]-(:Product)"
        "-[:HAS_IMAGE]->(:Image{downloaded:true}) RETURN count(p)")
    print(f"[link] of those, {no_line_img} are in lines with NO downloaded image "
          f"at all (genuinely no asset).")


if __name__ == "__main__":
    main()
