"""Read words from a file. The type is detected from the content, not the file name."""
import io
import re
import threading
import time
import zipfile
from xml.etree import ElementTree

import pypdfium2 as pdfium
import pytesseract
from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()  # iPhone .heic photos
pdf_lock = threading.Lock()  # PDFium is not thread-safe


def ocr(img, timeout=60):
    return pytesseract.image_to_string(img, timeout=timeout)


MAX_PAGES, MAX_OCR, MAX_CHARS = 50, 10, 200_000
MAX_IMAGE_PIXELS = 50_000_000  # accepted upload (a 48 MP phone photo fits)
MAX_OCR_PIXELS = 12_000_000  # size actually worked on, to bound memory
MAX_OCR_SECONDS = 120  # total OCR time for one upload
MAX_XML_BYTES = 20 * 1024 * 1024


def render_page(page):
    """Picture of a PDF page for OCR. Call with pdf_lock held. Huge page sizes are scaled down."""
    width, height = page.get_size()
    scale = min(2, (MAX_OCR_PIXELS / max(1, width * height)) ** 0.5)
    bitmap = page.render(scale=scale)
    try:
        return bitmap.to_pil().copy()
    finally:
        bitmap.close()


def read_pdf(data):
    """-> (page texts, total page count)"""
    pages, total, scanned = [], 0, 0
    deadline = time.monotonic() + MAX_OCR_SECONDS
    with pdf_lock:
        pdf = pdfium.PdfDocument(data)
        count = len(pdf)
    try:
        for n in range(min(count, MAX_PAGES)):
            picture = None
            with pdf_lock:  # only PDFium work is locked; OCR runs outside
                page = pdf[n]
                textpage = page.get_textpage()
                text = textpage.get_text_range().replace("\r", "").strip()
                if not text and scanned < MAX_OCR and time.monotonic() < deadline:  # scanned page
                    scanned += 1
                    picture = render_page(page)
                textpage.close()
                page.close()
            if picture is not None:
                text = ocr(picture)
            pages.append(text)
            total += len(text)
            if total >= MAX_CHARS:
                break
        return pages, count
    finally:
        with pdf_lock:
            pdf.close()


def read_image(img):
    if img.width * img.height > MAX_IMAGE_PIXELS:  # checked before the pixels are decoded
        raise ValueError("The image is too large.")
    if img.width * img.height > MAX_OCR_PIXELS:  # shrink first: for JPEG this also decodes smaller
        r = (MAX_OCR_PIXELS / (img.width * img.height)) ** 0.5
        img.thumbnail((max(1, int(img.width * r)), max(1, int(img.height * r))), reducing_gap=1.0)
    img = img.convert("RGBA")
    k = min(3, max(1, 1800 / img.width))  # tiny or see-through pictures read badly
    k = min(k, (MAX_OCR_PIXELS / (img.width * img.height)) ** 0.5)
    img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))))
    white = Image.new("RGBA", img.size, "white")
    return ocr(Image.alpha_composite(white, img).convert("RGB"))


def read_office(data):
    """Word, PowerPoint and Excel files are zip files full of XML."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 50 * 1024 * 1024:
            raise ValueError("file too big")
        names = z.namelist()
        parts = [n for n in names if re.fullmatch(r"word/document\.xml|ppt/slides/slide\d+\.xml", n)]
        parts.sort(key=lambda n: int(re.sub(r"\D", "", n) or 0))
        if "xl/workbook.xml" in names:  # Excel keeps its words here
            parts = [n for n in names if n == "xl/sharedStrings.xml"]
            paragraph = "si"
        else:
            paragraph = "p"
        if not parts:
            raise ValueError("this file type is not supported")
        if sum(z.getinfo(name).file_size for name in parts) > MAX_XML_BYTES:
            raise ValueError("file too big")
        lines = []
        for name in parts:
            for el in ElementTree.fromstring(z.read(name)).iter():
                if el.tag.endswith("}" + paragraph):
                    lines.append("".join(t.text or "" for t in el.iter() if t.tag.endswith("}t")))
    return "\n".join(lines)


def read_plain(data):
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        raise ValueError("this file type is not supported") from None
    if "\0" in text or text.startswith("{\\rtf"):
        raise ValueError("this file type is not supported")
    return text


def read_pages(data):
    """-> (page texts, total page count). Only PDFs have more than one page."""
    if data.startswith(b"%PDF"):
        try:
            return read_pdf(data)
        except pdfium.PdfiumError:
            raise ValueError("The PDF is damaged or could not be read.") from None
    if data.startswith(b"PK"):
        try:
            text = read_office(data)
        except (zipfile.BadZipFile, ElementTree.ParseError, RuntimeError, KeyError, NotImplementedError):
            raise ValueError("The Office document is damaged or could not be read.") from None
    else:
        try:
            img = Image.open(io.BytesIO(data))
        except UnidentifiedImageError:
            text = read_plain(data)
        except Image.DecompressionBombError:
            raise ValueError("The image is too large.") from None
        else:
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise ValueError("The image is too large.")
            try:
                text = read_image(img)
            except pytesseract.TesseractNotFoundError:
                raise
            except (OSError, RuntimeError, Image.DecompressionBombError):  # RuntimeError: OCR timeout
                raise ValueError("The image is damaged, too large or could not be read.") from None
    return [text.strip()], 1
