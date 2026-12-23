"""Page-by-page PDF text. pypdf reads text; OCR handles scanned pages."""
import io

import pypdfium2 as pdfium
from pypdf import PdfReader

from ..reader import ocr, pdf_lock

MAX_FILES, MAX_PAGES, MAX_CHARS, MAX_OCR = 5, 150, 200_000, 15


def scan_text(data, index):
    with pdf_lock:  # PDFium is not thread-safe
        return ocr(pdfium.PdfDocument(data)[index].render(scale=2).to_pil())


def read_documents(files):
    """files: [(name, bytes)] -> (pages, warnings). A bad file raises ValueError."""
    if len(files) > MAX_FILES:
        raise ValueError(f"Upload at most {MAX_FILES} PDFs.")
    pages, warnings, total, scanned = [], [], 0, 0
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
            if len(pages) >= MAX_PAGES or total >= MAX_CHARS:
                warnings.append(f"Size limit reached: {name} read only up to page {i}.")
                break
            try:
                text = (pdf.pages[i].extract_text() or "").strip()
            except Exception:
                text = ""
            if len(text) < 20:  # no text layer: probably a scanned page
                if scanned >= MAX_OCR:
                    warnings.append(f"{name} page {i + 1} skipped (scan limit).")
                    continue
                scanned += 1
                try:
                    text = scan_text(data, i).strip()
                except Exception:
                    warnings.append(f"{name} page {i + 1} could not be scanned.")
                    continue
            if text:
                text = text[: MAX_CHARS - total]
                total += len(text)
                found += 1
                pages.append({"file": name, "page": i + 1, "text": text})
        if not found:
            warnings.append(f"No readable text used from {name}.")
    if scanned:
        warnings.append(f"{scanned} scanned page(s) read with OCR. Check them for mistakes.")
    return pages, warnings
