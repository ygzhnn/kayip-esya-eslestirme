"""Test setinde her sinyalin başarısını ayrı ayrı ölçer."""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lostfound.embeddings.clip_encoder import ClipEncoder  # noqa: E402
from lostfound.embeddings.dino_encoder import DinoEncoder  # noqa: E402
from lostfound.images import open_upload  # noqa: E402
from lostfound.matching.extractor import describe  # noqa: E402
from lostfound.matching.scorer import Features, score_pair  # noqa: E402
from lostfound.ocr.postprocess import text_similarity  # noqa: E402
from lostfound.ocr.reader import OcrReader  # noqa: E402
from seed_demo import ITEMS  # noqa: E402


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def staff_text(row: dict) -> tuple[str, str]:
    """Görevlinin yazdığı eşya adı ve seçtiği kategori; demo listesinde olmayan eşyada setteki kategori adı."""
    title, category, _ = ITEMS.get(row["id"], (row["kategori"], "", ""))
    return title, category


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

    dino, clip, ocr = DinoEncoder(), ClipEncoder(), OcrReader()
    clip_owner, clip_found, clip_text = clip.encode_images(owner), clip.encode_images(found), clip.encode_texts(texts)
    dino_owner, dino_found = dino.encode_images(owner), dino.encode_images(found)
    ocr_owner, ocr_found = [ocr.read(im) for im in owner], [ocr.read(im) for im in found]
    sims = {
        "DINOv2 foto-foto": dino_owner @ dino_found.T,
        "CLIP foto-foto": clip_owner @ clip_found.T,
        "CLIP tarif-foto": clip_text @ clip_found.T,
    }

    n = len(rows)
    staff = [staff_text(r) for r in rows]
    titles = [clip.encode_texts(describe(title, category)) for title, category in staff]
    items = [
        Features(clip_img=clip_found[i], clip_txt=titles[i], dino=dino_found[i], ocr_text=ocr_found[i].text)
        for i in range(n)
    ]
    photo = [dict(clip_img=clip_owner[i], dino=dino_owner[i], ocr_text=ocr_owner[i].text) for i in range(n)]
    text = [dict(clip_txt=clip.encode_texts(describe(t, s[1])), description=t) for t, s in zip(texts, staff)]
    queries = {
        "SKOR foto": [Features(**p) for p in photo],
        "SKOR tarif": [Features(**t) for t in text],
        "SKOR foto + tarif": [Features(**p, **t) for p, t in zip(photo, text)],
    }
    fused = {k: np.array([[score_pair(q, it)[0] for it in items] for q in qs]) for k, qs in queries.items()}
    sims |= fused
    if args.compare_clip:
        eng = ClipEncoder("ViT-B-32", "laion2b_s34b_b79k")
        sims["CLIP (İng.) tarif-foto"] = eng.encode_texts(texts) @ eng.encode_images(found).T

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
    for r, ra, rb in zip(rows, ocr_owner, ocr_found):
        if r["ocr_metin"] or ra.text or rb.text:
            s = text_similarity(rb.text, r["tarif"], enough=1)
            print(
                f"{r['id']} beklenen={r['ocr_metin'] or '-':<6} a={ra.text or '-'} ({ra.confidence:.2f})  "
                f"b={rb.text or '-'} ({rb.confidence:.2f})  tarifle={'-' if s is None else f'{s:.2f}'}"
            )


if __name__ == "__main__":
    main()
