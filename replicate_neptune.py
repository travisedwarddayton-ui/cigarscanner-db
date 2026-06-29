"""Full replication of the Neptune (Cigar Scanner) source into Mongo `neptune`.

Faithful 1:1 collections (nothing dropped) + normalized child tables for relational access:
  neptune.products            raw product record (19,872)            _id=ProductId
  neptune.social_posts        raw social post (posts.jsonl, ~318k)   _id=Id
  neptune.dimensions          flattened taxonomy lookup              _id="<dim>:<valueId>"
  neptune.product_images      Images[] + BandHistory[] exploded      _id="<pid>:<kind>:<k>"
  neptune.product_prices      Prices/NeptunePrices/PartnerPrices     _id=ProductId
  neptune.product_ratings     RatingSummary                          _id=ProductId
  neptune.product_attributes  Attributes                             _id=ProductId

Idempotent (upsert by _id). Run:  .venv/bin/python replicate_neptune.py
"""
import glob
import json
import os
import time

from pymongo import MongoClient, UpdateOne

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = ROOT + "/data"
SOCIAL = "/home/deathstar/cigarscanner-social/posts.jsonl"
DB = MongoClient("mongodb://127.0.0.1:27017").neptune
BATCH = 2000


def _flush(coll, ops):
    if ops:
        coll.bulk_write(ops, ordered=False)
    return []


def replicate_products():
    prod, img, pr, rt, at = (DB.products, DB.product_images, DB.product_prices,
                             DB.product_ratings, DB.product_attributes)
    files = glob.glob(f"{DATA}/products/*.json")
    print(f"[neptune] products: {len(files)} files", flush=True)
    bp = bi = bpr = brt = bat = []
    bp, bi, bpr, brt, bat = [], [], [], [], []
    n = 0
    t0 = time.time()
    for f in files:
        try:
            d = json.load(open(f))
        except Exception:
            continue
        pid = d.get("ProductId")
        if pid is None:
            continue
        d["_id"] = pid
        bp.append(UpdateOne({"_id": pid}, {"$set": d}, upsert=True))
        # images (product) + band history
        for im in (d.get("Images") or []):
            k = im.get("Id")
            bi.append(UpdateOne({"_id": f"{pid}:img:{k}"},
                                {"$set": {"product_id": pid, "kind": "product",
                                          "url": im.get("ImageUrl"), "width": im.get("Width"),
                                          "height": im.get("Height"), "image_id": k}},
                                upsert=True))
        for j, bh in enumerate(d.get("BandHistory") or []):
            bi.append(UpdateOne({"_id": f"{pid}:band:{j}"},
                                {"$set": {"product_id": pid, "kind": "band",
                                          "url": bh.get("ImageUrl"),
                                          "image_type": bh.get("ImageType"),
                                          "order": bh.get("Order")}}, upsert=True))
        bpr.append(UpdateOne({"_id": pid}, {"$set": {"product_id": pid,
                   "Prices": d.get("Prices"), "NeptunePrices": d.get("NeptunePrices"),
                   "PartnerPrices": d.get("PartnerPrices")}}, upsert=True))
        if d.get("RatingSummary"):
            brt.append(UpdateOne({"_id": pid}, {"$set": {"product_id": pid,
                       **d["RatingSummary"]}}, upsert=True))
        if d.get("Attributes"):
            bat.append(UpdateOne({"_id": pid}, {"$set": {"product_id": pid,
                       **d["Attributes"]}}, upsert=True))
        n += 1
        if len(bp) >= BATCH:
            bp = _flush(prod, bp); bi = _flush(img, bi); bpr = _flush(pr, bpr)
            brt = _flush(rt, brt); bat = _flush(at, bat)
            print(f"[neptune] products {n}/{len(files)} {n/(time.time()-t0):.0f}/s", flush=True)
    _flush(prod, bp); _flush(img, bi); _flush(pr, bpr); _flush(rt, brt); _flush(at, bat)
    prod.create_index("LineId"); prod.create_index("Name")
    img.create_index("product_id"); pr.create_index("product_id")
    print(f"[neptune] products done: {prod.estimated_document_count()} products, "
          f"{img.estimated_document_count()} images", flush=True)


def replicate_social():
    coll = DB.social_posts
    if not os.path.exists(SOCIAL):
        print("[neptune] no posts.jsonl, skipping social", flush=True)
        return
    n, ops, t0 = 0, [], time.time()
    with open(SOCIAL) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            pid = d.get("Id")
            if pid is None:
                continue
            d["_id"] = str(pid)
            ops.append(UpdateOne({"_id": str(pid)}, {"$set": d}, upsert=True))
            n += 1
            if len(ops) >= BATCH:
                ops = _flush(coll, ops)
                if n % 20000 == 0:
                    print(f"[neptune] social {n} {n/(time.time()-t0):.0f}/s", flush=True)
    _flush(coll, ops)
    coll.create_index("ProductId"); coll.create_index("LineId"); coll.create_index("CreatedOn")
    print(f"[neptune] social done: {coll.estimated_document_count()} posts", flush=True)


def replicate_dimensions():
    coll = DB.dimensions
    d = json.load(open(f"{DATA}/dimensions.json"))
    ops = []
    for dim, vals in d.items():
        if not isinstance(vals, list):
            continue
        for i, v in enumerate(vals):
            if isinstance(v, dict):
                vid, name, extra = v.get("Id", i), v.get("Name"), v
            else:                       # scalar dimension (ring gauges, lengths)
                vid, name, extra = v, str(v), {"value": v}
            ops.append(UpdateOne({"_id": f"{dim}:{vid}"},
                                 {"$set": {"dimension": dim, "value_id": vid,
                                           "name": name, **extra}}, upsert=True))
    _flush(coll, ops)
    coll.create_index("dimension")
    print(f"[neptune] dimensions done: {coll.estimated_document_count()} values "
          f"across {len(d)} dimensions", flush=True)


if __name__ == "__main__":
    replicate_dimensions()
    replicate_products()
    replicate_social()
    print("\n[neptune] === REPLICATION COMPLETE ===", flush=True)
    for c in sorted(DB.list_collection_names()):
        print(f"   neptune.{c}: {DB[c].estimated_document_count():,}", flush=True)
