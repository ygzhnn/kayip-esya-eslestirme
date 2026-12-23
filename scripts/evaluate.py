"""Test setinde her sinyalin başarısını ayrı ayrı ölçer."""

import argparse
import csv
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lostfound.embeddings.clip_encoder import ClipEncoder  # noqa: E402
from lostfound.images import open_upload  # noqa: E402
from lostfound.matching.extractor import Extractor  # noqa: E402
from lostfound.matching.scorer import compare, score_pair  # noqa: E402
from lostfound.ocr.postprocess import text_similarity  # noqa: E402
from seed_demo import ITEMS  # noqa: E402

SIGNALS = {
    "clip_tile": "Yakın plan (CLIP)",
    "clip_img": "Genel görünüm (CLIP)",
    "dino": "Biçim (DINOv2)",
    "clip_txt": "Tarif (CLIP)",
}


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def staff_category(row: dict) -> str:
    """Görevlinin seçeceği kategori; demo listesinde olmayan eşyada boş."""
    return ITEMS[row["id"]][1] if row["id"] in ITEMS else ""


def ranks(sim: np.ndarray) -> np.ndarray:
    """Doğru eşyanın sırası (1 = en üstte). Eşitlikte kötü sıra verilir."""
    return (sim >= np.diag(sim)[:, None]).sum(axis=1)


def report(name: str, sim: np.ndarray, ids: list[str]) -> None:
    r = ranks(sim)
    other = sim[~np.eye(len(sim), dtype=bool)]
    missed = ", ".join(f"{ids[i]}->{ids[int(np.argmax(sim[i]))]}" for i in np.where(r > 1)[0])
    print(
        f"{name:<24} R@1 {np.mean(r <= 1):.2f}  R@3 {np.mean(r <= 3):.2f}  R@5 {np.mean(r <= 5):.2f}  "
        f"MRR {np.mean(1 / r):.2f}  aynı {np.diag(sim).mean():.2f}  farklı {other.mean():.2f}  "
        f"kaçan: {missed or '-'}"
    )


def report_lookalikes(name: str, sim: np.ndarray, ids: list[str], pairs: list[dict]) -> None:
    """Benzer eşyada doğru ile yanlış arasındaki skor farkı."""
    pos = {i: n for n, i in enumerate(ids)}
    parts = []
    for p in pairs:
        a, b = (Path(p[k]).stem.split("_")[0] for k in ("sahip", "bulunan"))
        if p["ayni_esya"] == "0":
            margin = sim[pos[a], pos[a]] - sim[pos[a], pos[b]]
            parts.append(f"{a}/{b} {margin:+.3f}")
    print(f"{name:<24} " + "  ".join(parts))


def report_threshold(sim: np.ndarray) -> None:
    """Eşiğe göre bulunan doğru eşya ve yanlış uyarı sayısı."""
    same = np.diag(sim)
    other = sim[~np.eye(len(sim), dtype=bool)]
    for t in np.arange(0.40, 0.90, 0.05):
        print(f"  eşik {t:.2f}  doğru {(same >= t).sum():>2}/{len(same)}  yanlış {(other >= t).sum():>3}/{len(other)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "eval")
    parser.add_argument("--compare-clip", action="store_true", help="İngilizce CLIP ile de karşılaştır")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not (args.data / "tarifler.csv").exists():
        sys.exit(f"Test seti yok: {args.data} klasörüne koyun (içeriği README'de).")

    rows = read_csv(args.data / "tarifler.csv")
    pairs = read_csv(args.data / "test.csv")
    ids = [r["id"] for r in rows]
    texts = [r["tarif"] for r in rows]
    # fotoğraflar uygulamadaki gibi açılsın
    owner = [open_upload((args.data / r["sahip"]).read_bytes()) for r in rows]
    found = [open_upload((args.data / r["bulunan"]).read_bytes()) for r in rows]

    extractor = Extractor()
    kinds = [staff_category(r) for r in rows]
    items = [extractor.extract(im, "", kind, stored=True) for im, kind in zip(found, kinds)]
    queries = [extractor.extract(im, text, kind) for im, text, kind in zip(owner, texts, kinds)]
    signals = [[compare(q, item) for item in items] for q in queries]
    sims = {label: np.array([[s[name] for s in row] for row in signals]) for name, label in SIGNALS.items()}

    only = {
        "SKOR foto": [replace(q, clip_txt=None, clip_part=None, clip_color=None, description="") for q in queries],
        "SKOR tarif": [replace(q, clip_img=None, clip_tile=None, dino=None, ocr_text="") for q in queries],
        "SKOR foto + tarif": queries,
    }
    fused = {k: np.array([[score_pair(q, item)[0] for item in items] for q in qs]) for k, qs in only.items()}
    sims |= fused
    if args.compare_clip:
        # iki model de eşyayı aramadan, fotoğrafın bütününe bakar
        eng = ClipEncoder("ViT-B-32", "laion2b_s34b_b79k")
        for label, model in (("CLIP çok dilli, tarif", extractor.clip), ("CLIP İngilizce, tarif", eng)):
            sims[label] = model.encode_texts(texts) @ model.encode_images(found).T

    print(f"\n{len(rows)} eşya, rastgele R@1 = {1 / len(rows):.2f}\n")
    for name, sim in sims.items():
        report(name, sim, ids)

    print("\nBenzer eşyalarda fark (artı = doğru eşya önde)")
    for name, sim in sims.items():
        report_lookalikes(name, sim, ids, pairs)

    for name, sim in fused.items():
        print(f"\n{name}")
        report_threshold(sim)

    print("\nOCR")
    for r, a, b in zip(rows, queries, items):
        if r["ocr_metin"] or a.ocr_text or b.ocr_text:
            s = text_similarity(b.ocr_text, r["tarif"], enough=1)
            print(
                f"{r['id']} beklenen={r['ocr_metin'] or '-':<6} a={a.ocr_text or '-'} ({a.ocr_confidence:.2f})  "
                f"b={b.ocr_text or '-'} ({b.ocr_confidence:.2f})  tarifle={'-' if s is None else f'{s:.2f}'}"
            )


if __name__ == "__main__":
    main()
