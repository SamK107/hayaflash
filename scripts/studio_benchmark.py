"""Mesure HayaStudio (SPEC_09 §9-10) : temps et memoire du detourage + exemples avant/apres.

Un modele par execution (memoire propre) :
    python scripts/studio_benchmark.py --model isnet-general-use --images <dossier> --out <sortie>
Sorties : <out>/<modele>/<nom>_avant_apres.jpg, resume.json (temps par image, pic memoire).
Sur le staging, a lancer dans le conteneur worker-studio SEULEMENT apres accord du mainteneur.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw  # noqa: E402

from studio.services import images  # noqa: E402


def rss_mb() -> float:
    import psutil

    mi = psutil.Process(os.getpid()).memory_info()
    return getattr(mi, "peak_wset", mi.rss) / 1048576  # pic reel sous Windows, RSS sinon


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    from rembg import new_session, remove

    files = sorted(p for p in Path(a.images).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    if a.limit:
        files = files[: a.limit]
    out = Path(a.out) / a.model
    out.mkdir(parents=True, exist_ok=True)
    base = rss_mb()
    t0 = time.monotonic()
    session = new_session(a.model)
    load_s = time.monotonic() - t0
    after_load = rss_mb()
    rows = []
    for p in files:
        src = images.load_for_work(str(p))
        t = time.monotonic()
        rgba = remove(src.convert("RGB"), session=session).convert("RGBA")
        cut_s = time.monotonic() - t
        ratio = images.alpha_ratio(rgba)
        final = images.compose(rgba if ratio >= images.MIN_ALPHA_RATIO else images.opaque(src), shadow=True)
        total_s = time.monotonic() - t
        left = src.convert("RGB")
        left.thumbnail((540, 540))
        sheet = Image.new("RGB", (1100, 560), (235, 235, 235))
        sheet.paste(left, (10 + (540 - left.width) // 2, 10 + (540 - left.height) // 2))
        right = final.copy()
        right.thumbnail((540, 540))
        sheet.paste(right, (550 + (540 - right.width) // 2, 10))
        ImageDraw.Draw(sheet).text((12, 540), f"{p.parent.name}/{p.name}  |  {a.model}  {cut_s:.1f}s", fill=(0, 0, 0))
        sheet.save(out / f"{p.parent.name}_{p.stem}_avant_apres.jpg", quality=88)
        rows.append({"image": f"{p.parent.name}/{p.name}", "cutout_s": round(cut_s, 2), "total_s": round(total_s, 2),
                     "alpha_ratio": round(ratio, 3), "rss_mb": round(rss_mb())})
    secs = [r["cutout_s"] for r in rows]
    summary = {
        "model": a.model, "images": len(rows), "load_s": round(load_s, 2),
        "mem_base_mb": round(base), "mem_after_load_mb": round(after_load), "mem_peak_mb": round(rss_mb()),
        "cutout_s_mean": round(statistics.mean(secs), 2), "cutout_s_max": max(secs),
        "cutout_s_first": secs[0], "rows": rows,
    }
    (out / "resume.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
