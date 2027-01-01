"""Turn an uploaded file into pages of text. Content is data only; nothing in it is executed."""

import csv
import io
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import docx
import openpyxl
import pdfplumber
import pypdfium2
from PIL import Image

MAX_PAGES = 200
MAX_CHARS = 2_000_000
MIN_TEXT_PER_PAGE = 20  # fewer characters than this means the page is probably a scan
OCR_TIMEOUT = 90
Image.MAX_IMAGE_PIXELS = 40_000_000


class ExtractionError(Exception):
    pass


@dataclass
class Page:
    number: int | None  # None for formats without fixed pages
    locator: str
    text: str
    method: str = "text"
    confidence: float | None = None


def ocr(image: Image.Image) -> tuple[str, float | None]:
    """Run Tesseract and return (text, mean word confidence 0-100)."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "page.png"
        image.convert("L").save(source)
        try:
            done = subprocess.run(  # noqa: S603 - fixed command, our own temporary path
                ["tesseract", str(source), "stdout", "-l", "eng", "--psm", "4", "tsv"],  # noqa: S607
                capture_output=True, text=True, timeout=OCR_TIMEOUT, check=True)
        except FileNotFoundError:
            raise ExtractionError("OCR is not installed (tesseract)") from None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ExtractionError("OCR failed on this image") from None
    lines: dict[tuple, list[str]] = {}
    scores = []
    for row in csv.DictReader(io.StringIO(done.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        if row["level"] != "5" or not word:
            continue
        lines.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append(word)
        scores.append(float(row["conf"]))
    text = "\n".join(" ".join(words) for words in lines.values())
    return text, round(sum(scores) / len(scores), 2) if scores else None


def _pdf(content: bytes) -> list[Page]:
    pages = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        if len(pdf.pages) > MAX_PAGES:
            raise ExtractionError(f"More than {MAX_PAGES} pages")
        scans = None
        for number, page in enumerate(pdf.pages, 1):
            text = (page.extract_text() or "").strip()
            if len(text) >= MIN_TEXT_PER_PAGE:
                pages.append(Page(number, f"page {number}", text))
                continue
            scans = scans or pypdfium2.PdfDocument(content)
            if max(page.width, page.height) > 2000:
                raise ExtractionError("Page is too large to scan")
            text, confidence = ocr(scans[number - 1].render(scale=200 / 72).to_pil())
            pages.append(Page(number, f"page {number}", text, "ocr", confidence))
    return pages


def _docx(content: bytes) -> list[Page]:
    document = docx.Document(io.BytesIO(content))
    lines = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        lines += [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
    return [Page(None, "document", "\n".join(lines))]


def _xlsx(content: bytes) -> list[Page]:
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    pages, total = [], 0
    for sheet in book.worksheets:
        lines = []
        for row in sheet.iter_rows(values_only=True):
            line = " | ".join("" if v is None else str(v) for v in row)
            total += len(line)
            if total > MAX_CHARS:
                raise ExtractionError("Workbook contains too much text")
            lines.append(line)
        pages.append(Page(None, f"sheet {sheet.title}"[:100], "\n".join(lines)))
    return pages


def extract(content: bytes, content_type: str) -> list[Page]:
    try:
        if content_type == "application/pdf":
            pages = _pdf(content)
        elif content_type.startswith("image/"):
            text, confidence = ocr(Image.open(io.BytesIO(content)))
            pages = [Page(1, "page 1", text, "ocr", confidence)]
        elif content_type == "text/csv":
            pages = [Page(None, "table", content.decode("utf-8-sig").strip())]
        elif content_type.endswith("wordprocessingml.document"):
            pages = _docx(content)
        else:
            pages = _xlsx(content)
    except ExtractionError:
        raise
    except Exception as exc:  # parsers raise many types on damaged files
        raise ExtractionError(f"The file could not be read ({type(exc).__name__})") from exc
    for page in pages:
        page.text = page.text.replace("\x00", "")
    if sum(len(p.text) for p in pages) > MAX_CHARS:
        raise ExtractionError("Document contains too much text")
    if not any(p.text.strip() for p in pages):
        raise ExtractionError("No text found")
    return pages
