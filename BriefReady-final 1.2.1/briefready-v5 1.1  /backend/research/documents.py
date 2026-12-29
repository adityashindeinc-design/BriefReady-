"""Page-by-page PDF text. pypdf reads text; OCR handles scanned pages."""
import io
import math
import re
import time
import unicodedata
from collections import Counter

import pypdfium2 as pdfium
from pypdf import PdfReader
from pytesseract import TesseractNotFoundError

from ..reader import MAX_OCR_SECONDS, ocr, pdf_lock, render_page

MAX_FILES, MAX_PAGES, MAX_CHARS, MAX_OCR = 5, 150, 200_000, 15


def scan_text(data, index, timeout=60):
    with pdf_lock:  # PDFium is not thread-safe
        pdf = pdfium.PdfDocument(data)
        try:
            picture = render_page(pdf[index])
        finally:
            pdf.close()
    return ocr(picture, timeout=timeout)


def _extract_page(page):
    """Prefer positioned layout text; fall back to normal reading order for unusual PDFs."""
    try:
        text = page.extract_text(extraction_mode="layout")
    except Exception:
        text = None
    if text and text.strip():
        return text, False
    try:
        return page.extract_text() or "", True
    except Exception:
        return "", True


def _margin_key(line):
    line = " ".join(unicodedata.normalize("NFKC", line).split()).casefold()
    return re.sub(r"\d+", "#", line) if len(line) <= 80 else line


def _remove_repeated_margins(pages, layout_page_ids):
    """Remove short repeated top/bottom lines while retaining page-specific body text."""
    by_file = {}
    for page in pages:
        by_file.setdefault(page["file"], []).append(page)
    removed = False
    for entries in by_file.values():
        candidates = []
        counts = Counter()
        for page in entries:
            lines = page["text"].splitlines()
            nonempty = [i for i, line in enumerate(lines) if line.strip()]
            if ((page["file"], page["page"]) not in layout_page_ids
                    or not lines or len(nonempty) <= 2):
                candidates.append((lines, set()))
                continue
            margin = max(2, math.ceil(len(lines) * 0.1))
            edges = [i for i, line in enumerate(lines)
                     if line.strip() and (i < margin or i >= len(lines) - margin)]
            keys = {_margin_key(lines[i]) for i in edges if len(lines[i].strip()) <= 80}
            candidates.append((lines, set(edges)))
            counts.update(keys)
        threshold = max(3, math.ceil(len(entries) * 0.6))
        repeated = {key for key, count in counts.items() if count >= threshold}
        for page, (lines, edge_indexes) in zip(entries, candidates):
            for index in edge_indexes:
                if len(lines[index].strip()) <= 80 and _margin_key(lines[index]) in repeated:
                    lines[index] = ""
                    removed = True
            page["text"] = "\n".join(lines).strip()
    return removed


def read_documents(files):
    """files: [(name, bytes)] -> (pages, warnings). A bad file raises ValueError."""
    if len(files) > MAX_FILES:
        raise ValueError(f"Upload at most {MAX_FILES} PDFs.")
    pages, warnings, total, scanned, ocr_attempted, pages_seen = [], [], 0, 0, 0, 0
    layout_page_ids = set()
    deadline = time.monotonic() + MAX_OCR_SECONDS
    ocr_unavailable = False
    layout_fallback = False
    for name, data in files:
        if not data.startswith(b"%PDF"):
            raise ValueError(f"{name} is not a PDF.")
        try:
            pdf = PdfReader(io.BytesIO(data))
            if pdf.is_encrypted and not pdf.decrypt(""):
                raise ValueError(f"{name} is password protected.")
            count = len(pdf.pages)
        except ValueError:
            raise
        except Exception:
            raise ValueError(f"{name} is damaged and cannot be read.") from None
        found = 0
        for i in range(count):
            if pages_seen >= MAX_PAGES or total >= MAX_CHARS:
                warnings.append(f"Size limit reached: {name} read only up to page {i + 1}.")
                break
            pages_seen += 1
            text, used_fallback = _extract_page(pdf.pages[i])
            layout_fallback = layout_fallback or used_fallback
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
            if text and not used_fallback:
                layout_page_ids.add((name, i + 1))
            if len(text) < 20:  # no text layer: probably a scanned page
                remaining = deadline - time.monotonic()
                if ocr_unavailable:
                    continue
                if ocr_attempted >= MAX_OCR:
                    warnings.append(f"{name} page {i + 1} skipped (OCR page limit).")
                    continue
                if remaining < 1:
                    warnings.append(f"{name} page {i + 1} skipped (OCR time limit).")
                    continue
                ocr_attempted += 1
                try:
                    timeout = max(1, min(60, math.ceil(remaining)))
                    text = scan_text(data, i, timeout=timeout).strip()
                    scanned += bool(text)
                except TesseractNotFoundError:
                    ocr_unavailable = True
                    continue
                except Exception:
                    warnings.append(f"{name} page {i + 1} could not be scanned.")
                    continue
            if text:
                remaining_chars = MAX_CHARS - total
                if len(text) > remaining_chars:
                    text = text[:remaining_chars]
                    warnings.append(f"Size limit reached: {name} text was truncated at page {i + 1}.")
                total += len(text)
                found += 1
                pages.append({"file": name, "page": i + 1, "text": text})
        if not found:
            warnings.append(f"No readable text used from {name}.")
    if layout_fallback:
        warnings.append("Some pages required the plain-text extraction fallback.")
    if ocr_unavailable:
        warnings.append("Scanned pages need OCR, but Tesseract is not installed on this server.")
    if scanned:
        warnings.append(f"{scanned} scanned page(s) read with OCR. Check them for mistakes.")
    if _remove_repeated_margins(pages, layout_page_ids):
        warnings.append("Repeated page headers or footers were removed from the extracted text.")
    return pages, warnings
