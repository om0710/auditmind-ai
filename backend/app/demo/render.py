"""Turn document specifications into real PDF, DOCX and scanned-image files."""

import csv
import io
import textwrap

import docx
import openpyxl
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.demo.generator import MARK


def _wrapped(lines: list[str], width: int = 92) -> list[str]:
    return [part for line in [MARK, *lines] for part in textwrap.wrap(line, width)]


def pdf(lines: list[str]) -> bytes:
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4, invariant=1)
    y = A4[1] - 60
    for line in _wrapped(lines):
        if y < 60:
            page.showPage()
            y = A4[1] - 60
        page.setFont("Helvetica", 10)
        page.drawString(50, y, line)
        y -= 18
    page.save()
    return out.getvalue()


def word(lines: list[str]) -> bytes:
    document = docx.Document()
    for line in [MARK, *lines]:
        document.add_paragraph(line)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def scan(lines: list[str]) -> bytes:
    """An image with no text layer, so it needs OCR."""
    wrapped = _wrapped(lines, 80)
    image = Image.new("L", (1240, 120 + 42 * len(wrapped)), 252)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=24)
    for n, line in enumerate(wrapped):
        draw.text((60, 60 + 42 * n), line, fill=20, font=font)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


RENDERERS = {"pdf": pdf, "docx": word, "png": scan}


def payment_register(payments: list[dict]) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Payments"
    sheet.append(["reference", "vendor_code", "paid_on", "amount_inr", MARK])
    for p in payments:
        sheet.append([p["reference"], p["vendor"], p["paid_on"].isoformat(), float(p["amount"])])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def vendor_master(vendors: list[dict]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["code", "name", "category", "account_last4", MARK])
    for v in vendors:
        writer.writerow([v["code"], v["name"], v["category"], v["bank_account"][-4:]])
    return out.getvalue().encode()
