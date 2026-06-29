"""Scrub the NeptuneCigar.com watermark on `prodimgl` web-listing images.

For every prodimgl/{fn} we ensure a CLEAN same-filename twin exists on disk, preferring the
small `prodimgonowm` (no-watermark, ~33KB) and falling back to the hi-res clean `prodimgo`
only where nowm is absent. Skips files whose clean twin already exists. Re-linking happens in
master_doc (clean_local: prodimgl→prodimgonowm/prodimgo).

Run:  .venv/bin/python scrub_watermarks.py
"""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
IMG = ROOT + "/data/images"
SRC = IMG + "/prodimgl"
NOWM, ORIG = IMG + "/prodimgonowm", IMG + "/prodimgo"
BASE = "https://images.neptunecigar.com/"
UA = "Mozilla/5.0 (Linux; Android 11) cigarscanner-mirror"
WORKERS = 10
_lock = threading.Lock()
_st = {"nowm": 0, "orig": 0, "skip": 0, "fail": 0}


def _get(folder, fn, dstdir):
    for _ in range(3):
        try:
            r = requests.get(f"{BASE}{folder}/{fn}", headers={"User-Agent": UA}, timeout=20)
            if r.status_code == 200 and r.content:
                tmp = os.path.join(dstdir, fn + ".tmp")
                with open(tmp, "wb") as f:
                    f.write(r.content)
                os.replace(tmp, os.path.join(dstdir, fn))
                return True
            if r.status_code == 404:
                return False
        except Exception:
            time.sleep(0.4)
    return False


def fetch(fn):
    # already have a clean twin?
    if (os.path.exists(os.path.join(NOWM, fn)) or os.path.exists(os.path.join(ORIG, fn))):
        with _lock:
            _st["skip"] += 1
        return
    if _get("prodimgonowm", fn, NOWM):
        with _lock:
            _st["nowm"] += 1
        return
    if _get("prodimgo", fn, ORIG):       # fallback: hi-res clean master
        with _lock:
            _st["orig"] += 1
        return
    with _lock:
        _st["fail"] += 1


def main():
    os.makedirs(NOWM, exist_ok=True)
    os.makedirs(ORIG, exist_ok=True)
    files = sorted(os.listdir(SRC))
    print(f"[scrub] {len(files)} prodimgl files → clean twins (nowm-first)", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for i, _ in enumerate(ex.map(fetch, files), 1):
            if i % 1000 == 0:
                with _lock:
                    print(f"[scrub] {i}/{len(files)} nowm={_st['nowm']} orig={_st['orig']} "
                          f"skip={_st['skip']} fail={_st['fail']} "
                          f"{i/(time.time()-t0):.0f}/s", flush=True)
    print(f"[scrub] DONE nowm={_st['nowm']} orig={_st['orig']} skip={_st['skip']} "
          f"fail={_st['fail']} in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
