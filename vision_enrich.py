#!/usr/bin/env python3
"""Phase A of the vision pass: Qwen2.5-VL over the downloaded image mirror,
classified into the vLLM taxonomy (TAXONOMY.md §7). Vision = evidence.

For each downloaded :Image node it stores a structured read + caption and links
into the graph:
  reused axes  -> existing :WrapperColor / :Vitola (no parallel vocab)
  native axes  -> :ImageType / :Packaging / :BandColor / :BandMotif / :VisualShade
  identity     -> :Brand via band-text OCR (conservative containment)
Loads Qwen2.5-VL DIRECTLY (owns GPU; not the swap-prone :8078 service).
Resumable/idempotent: skips Image nodes that already have a caption.
Phase B (embed_captions.py) embeds the captions into the shared 4096-d index.

Run:  PYTHONPATH=/mnt/projects/dev/cigar-aficionado-db .venv/bin/python vision_enrich.py
"""
import os
import time

os.environ.setdefault("HF_HOME", "/mnt/projects/cache/huggingface")

from falkordb import FalkorDB
from graphsync import vision as V

HOST = os.environ.get("FALKOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("FALKOR_PORT", "6385"))
GRAPH = os.environ.get("FALKOR_GRAPH", "cigarscanner")
ROOT = os.path.dirname(os.path.abspath(__file__))
IMGDIR = ROOT + "/data/images"
SLICE = 4000

PROMPT = (
 "You are a cigar expert examining a product photo. Return ONLY a JSON object with keys: "
 '"image_type" (one of band_shot, single_stick, box_packaging, bundle, lifestyle, label_art), '
 '"packaging" (one of cellophane, tube, box, bundle, jar, coffin, single, none), '
 '"wrapper_shade" (one of "Double Claro","Claro","Colorado Claro","Colorado",'
 '"Colorado Maduro","Maduro","Oscuro", or null), '
 '"vitola" (shape e.g. Robusto/Toro/Churchill/Corona, or null), '
 '"band_text" (text read off the band, or null), '
 '"band_colors" (array of color words), '
 '"band_motifs" (array from script,crest,animal,flag,portrait,geometric,minimalist,ornate,foil,embossed), '
 '"visual_shade" (array from oily,toothy,plume,discolored,pristine), '
 '"caption" (one vivid sentence). Use null/empty when unsure.'
)

NATIVE = [  # (json_key, is_list, node_label, rel)
    ("image_type", False, "ImageType", "IS_TYPE"),
    ("packaging", False, "Packaging", "HAS_PACKAGING"),
    ("band_colors", True, "BandColor", "HAS_BAND_COLOR"),
    ("band_motifs", True, "BandMotif", "HAS_MOTIF"),
    ("visual_shade", True, "VisualShade", "SHOWS_SURFACE"),
]


def g():
    return FalkorDB(host=HOST, port=PORT).select_graph(GRAPH)


def _clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if s.lower() in ("", "null", "none", "n/a") else s


def store(graph, path, r):
    cap = _clean(r.get("caption")) or ""
    band = _clean(r.get("band_text"))
    itype = _clean(r.get("image_type"))
    graph.query(
        "MATCH (i:Image {url:$u}) SET i.caption=$cap, i.band_text=$band, "
        "i.vision_type=$it, i.vision=true",
        {"u": path, "cap": cap, "band": band, "it": itype})
    # reused axes -> existing controlled nodes ONLY (no junk vocab)
    shade = _clean(r.get("wrapper_shade"))
    if shade:
        graph.query("MATCH (i:Image {url:$u}),(w:WrapperColor {Name:$n}) "
                    "MERGE (i)-[:SHOWS_SHADE]->(w)", {"u": path, "n": shade})
    vit = _clean(r.get("vitola"))
    if vit:
        graph.query("MATCH (i:Image {url:$u}),(v:Vitola {Name:$n}) "
                    "MERGE (i)-[:SHOWS_SHAPE]->(v)", {"u": path, "n": vit})
    # native axes
    for key, is_list, label, rel in NATIVE:
        vals = r.get(key) if is_list else [r.get(key)]
        for raw in (vals or []):
            val = _clean(raw)
            if not val:
                continue
            graph.query(
                f"MATCH (i:Image {{url:$u}}) MERGE (n:{label} {{name:$n}}) "
                f"MERGE (i)-[:{rel}]->(n)", {"u": path, "n": val.lower()})
    # identity: band text -> Brand (conservative containment, len>=4)
    if band and len(band) >= 4:
        graph.query(
            "MATCH (i:Image {url:$u}),(b:Brand) "
            "WHERE size(b.Name)>=4 AND (toLower($t) CONTAINS toLower(b.Name) "
            "  OR toLower(b.Name) CONTAINS toLower($t)) "
            "MERGE (i)-[:READS_BAND]->(b)", {"u": path, "t": band})


def main():
    graph = g()
    total = graph.query(
        "MATCH (i:Image) WHERE i.downloaded=true AND i.caption IS NULL "
        "AND i.kind<>'line_band_sm' RETURN count(i)").result_set[0][0]
    print(f"[vision] {total} images to read (Qwen2.5-VL)", flush=True)
    if not total:
        return
    V.load_vlm()
    n, t0, fail = 0, time.time(), 0
    while True:
        pend = graph.query(
            "MATCH (i:Image) WHERE i.downloaded=true AND i.caption IS NULL "
            f"AND i.kind<>'line_band_sm' RETURN i.url LIMIT {SLICE}").result_set
        if not pend:
            break
        for row in pend:
            path = row[0]
            fp = f"{IMGDIR}/{path}"
            try:
                r = V.read_image(fp, PROMPT, max_new_tokens=220)
                if not isinstance(r, dict):
                    r = {}
                store(graph, path, r)
            except Exception as e:
                fail += 1
                # mark attempted so we don't loop forever on a bad file
                graph.query("MATCH (i:Image {url:$u}) SET i.caption='', "
                            "i.vision=false", {"u": path})
                if fail <= 5:
                    print(f"[vision] fail {path}: {str(e)[:80]}", flush=True)
            n += 1
            if n % 100 == 0:
                rate = n / (time.time() - t0)
                eta = (total - n) / rate / 3600
                print(f"[vision] {n}/{total}  {rate:.2f}/s  ETA {eta:.1f}h  fail={fail}",
                      flush=True)
    print(f"[vision] done: {n} images in {(time.time()-t0)/3600:.2f}h fail={fail}",
          flush=True)


if __name__ == "__main__":
    main()
