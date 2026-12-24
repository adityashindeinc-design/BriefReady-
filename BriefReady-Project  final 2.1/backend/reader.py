"""Read words from a file. The type is detected from the content, not the file name."""
import io
import re
import threading
import zipfile
from xml.etree import ElementTree

import pypdfium2 as pdfium
import pytesseract
from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()  # iPhone .heic photos
pdf_lock = threading.Lock()  # PDFium is not thread-safe


def ocr(img):
    return pytesseract.image_to_string(img, timeout=60)


def read_pdf(data):
    out = ""
    with pdf_lock:
        pdf = pdfium.PdfDocument(data)
        for n in range(min(len(pdf), 10)):
            page = pdf[n]
            text = page.get_textpage().get_text_range().replace("\r", "").strip()
            out += (text or ocr(page.render(scale=2).to_pil())) + "\n"  # no text = scanned page
            if len(out) >= 5000:
                break
    return out


def read_image(img):
    img = img.convert("RGBA")
    k = min(3, max(1, 1800 / img.width))  # tiny or see-through pictures read badly
    img = img.resize((int(img.width * k), int(img.height * k)))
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


def read_file(data):
    if data.startswith(b"%PDF"):
        try:
            text = read_pdf(data)
        except pdfium.PdfiumError:
            raise ValueError("The PDF is damaged or could not be read.") from None
    elif data.startswith(b"PK"):
        try:
            text = read_office(data)
        except (zipfile.BadZipFile, ElementTree.ParseError):
            raise ValueError("The Office document is damaged or could not be read.") from None
    else:
        try:
            img = Image.open(io.BytesIO(data))
        except UnidentifiedImageError:
            text = read_plain(data)
        else:
            try:
                text = read_image(img)
            except pytesseract.TesseractNotFoundError:
                raise
            except OSError:
                raise ValueError("The image is damaged or could not be read.") from None
    return text.strip()[:5000]
