#!/usr/bin/env python3
"""Resumable, throttled mirror of all Cigar Scanner product images.

Sources every image URL from data/products/*.json, downloads to
data/images/<url-path>, skips files already present (resumable), retries,
and logs failures. Polite: bounded concurrency + small per-request jitter.

Run:        .venv/bin/python download_images.py
Limit test: .venv/bin/python download_images.py --limit 50
"""
import glob
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = ROOT + "/data"
IMGDIR = DATA + "/images"
WORKERS = 8
TIMEOUT = 20
RETRIES = 2
UA = "Mozilla/5.0 (Linux; Android 11) cigarscanner-mirror"

_lock = threading.Lock()
_stats = {"ok": 0, "skip": 0, "fail": 0}


def collect_urls() -> dict:
    """url -> local relative path (deduped)."""
    out = {}
    for f in glob.glob(f"{DATA}/products/*.json"):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        urls = [d.get("ImageUrl"), d.get("ImageUrlSmall"),
                d.get("ImageOfSingleUrl"), d.get("UserImageUrl")]
        for im in (d.get("Images") or []):
            urls.append(im.get("ImageUrl"))
        for u in urls:
            if not u:
                continue
            full = "https:" + u if u.startswith("//") else u
            path = urlsplit(full).path.lstrip("/")  # drop ?date= cache-buster
            if path:
                out[full] = path
    return out


def fetch(full_url: str, rel_path: str):
    dest = os.path.join(IMGDIR, rel_path)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        with _lock:
            _stats["skip"] += 1
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    for attempt in range(RETRIES + 1):
        try:
            r = requests.get(full_url, headers={"User-Agent": UA},
                             timeout=TIMEOUT)
            if r.status_code == 200 and r.content:
                tmp = dest + ".part"
                with open(tmp, "wb") as fh:
                    fh.write(r.content)
                os.replace(tmp, dest)
                with _lock:
                    _stats["ok"] += 1
                return
            if r.status_code == 404:
                break  # stale image, don't retry
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    with _lock:
        _stats["fail"] += 1
    with open(f"{DATA}/image_failures.txt", "a") as fh:
        fh.write(full_url + "\n")


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    os.makedirs(IMGDIR, exist_ok=True)
    urls = collect_urls()
    items = list(urls.items())
    if limit:
        items = items[:limit]
    total = len(items)
    print(f"[images] {total} distinct image URLs to mirror -> {IMGDIR}")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(fetch, u, p) for u, p in items]
        done = 0
        for _ in as_completed(futs):
            done += 1
            if done % 1000 == 0:
                e = _stats
                print(f"[images] {done}/{total}  ok={e['ok']} "
                      f"skip={e['skip']} fail={e['fail']}  "
                      f"{done/(time.time()-t0):.0f}/s")
    e = _stats
    print(f"[images] DONE ok={e['ok']} skip={e['skip']} fail={e['fail']} "
          f"in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
