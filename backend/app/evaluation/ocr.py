"""OCR accuracy on the demo invoices rendered as images: python -m app.evaluation.ocr

Each invoice is read twice: as a clean image and as a tilted, blurred, noisy "poor scan".
A field counts only if its exact text appears in the OCR output.
"""

import io
import json
import random
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageFilter

from app.demo import render
from app.demo.generator import generate
from app.rag.extract import ocr

ROOT = Path(__file__).resolve().parents[3]


def degrade(image: Image.Image, seed: int) -> Image.Image:
    rng = random.Random(seed)  # noqa: S311 - reproducible test noise
    image = image.rotate(rng.uniform(-1.5, 1.5), expand=True, fillcolor=250)
    image = image.resize((int(image.width * 0.7), int(image.height * 0.7)))
    image = image.filter(ImageFilter.GaussianBlur(0.6))
    for _ in range(image.width * image.height // 200):
        image.putpixel((rng.randrange(image.width), rng.randrange(image.height)),
                       rng.randrange(60, 200))
    return image


def read(case: tuple) -> dict:
    index, spec, fields = case
    image = Image.open(io.BytesIO(render.scan(spec["lines"]))).convert("L")
    result = {}
    for variant, picture in (("clean", image), ("poor", degrade(image, index))):
        text, confidence = ocr(picture)
        flat = re.sub(r"\s+", " ", text)
        result[variant] = {"confidence": confidence,
                           "fields": {name: value in flat for name, value in fields.items()}}
    return result


def main() -> None:
    data = generate(42)
    specs = {d["key"]: d for d in data.documents}
    names = {v["key"]: v["name"] for v in data.rows["vendors"]}
    cases = []
    for index, invoice in enumerate(data.rows["invoices"]):
        fields = {"invoice_number": invoice["number"], "vendor": names[invoice["vendor"]],
                  "total": f"{invoice['total']:,}", "gst": f"{invoice['tax_amount']:,}"}
        if invoice["po"]:
            fields["purchase_order"] = invoice["po"]
        cases.append((index, specs[invoice["document"]], fields))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read, cases))

    summary = {}
    for variant in ("clean", "poor"):
        by_field: dict[str, list[bool]] = {}
        for r in results:
            for name, ok in r[variant]["fields"].items():
                by_field.setdefault(name, []).append(ok)
        scores = [r[variant]["confidence"] for r in results]
        summary[variant] = {
            "exact_match": {k: round(sum(v) / len(v), 3) for k, v in by_field.items()},
            "documents_with_all_fields": round(
                sum(all(r[variant]["fields"].values()) for r in results) / len(results), 3),
            "mean_confidence": round(sum(scores) / len(scores), 1)}
    version = subprocess.run(["tesseract", "--version"], capture_output=True,  # noqa: S607
                             text=True, check=False).stdout.split("\n")[0]
    report = {"measured_at": datetime.now(UTC).isoformat(timespec="seconds"), "engine": version,
              "invoices": len(results), "results": summary,
              "note": "Machine-rendered single-column text. Real scans will be worse."}
    path = ROOT / "data" / "evaluation" / "reports" / "ocr.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
