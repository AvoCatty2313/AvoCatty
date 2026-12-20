from pathlib import Path
import io, zipfile, tarfile, hashlib, csv
from datetime import datetime
import os, sys


def _ocr_language_config():
    """Use bundled OCR language data when present; UI language remains Ukrainian."""
    candidates = []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(Path(sys._MEIPASS) / "ocr" / "tessdata")
    candidates.append(Path(__file__).resolve().parent.parent / "ocr" / "tessdata")
    for directory in candidates:
        if all((directory / f"{lang}.traineddata").is_file() for lang in ("ukr", "rus", "eng")):
            os.environ["TESSDATA_PREFIX"] = str(directory)
            return "ukr+rus+eng", f'--tessdata-dir "{directory}"'
    return "ukr+rus+eng", ""

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()

def extract_text(name, data):
    ext = Path(name).suffix.lower()
    try:
        if ext == ".pdf":
            import fitz
            doc = fitz.open(stream=data, filetype="pdf")
            # OCR page-by-page so mixed PDFs (selectable text + scanned pages)
            # do not silently lose text from image-only pages.
            pages = []
            for page in doc:
                page_text = page.get_text().strip()
                if not page_text:
                    try:
                        import pytesseract
                        from PIL import Image
                        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                        image = Image.open(io.BytesIO(pix.tobytes("png")))
                        page_text = pytesseract.image_to_string(image, lang=_ocr_language_config()[0], config=_ocr_language_config()[1])
                    except Exception:
                        page_text = ""
                pages.append(page_text)
            return "\n\n".join(pages)
        if ext == ".docx":
            from docx import Document
            doc = Document(io.BytesIO(data))
            chunks = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if values:
                        chunks.append(" | ".join(values))
            return "\n".join(chunks)
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            chunks = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v) for v in row if v is not None]
                    if vals: chunks.append(" | ".join(vals))
            return "\n".join(chunks)
        if ext in (".txt", ".csv", ".rtf"):
            return data.decode("utf-8", errors="replace")
        if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
            return ocr_bytes(data, "image")
    except Exception as e:
        return f"[Помилка читання: {e}]"
    return ""

def ocr_bytes(data, kind):
    try:
        import pytesseract
        from PIL import Image
        if kind == "pdf":
            import fitz
            pdf = fitz.open(stream=data, filetype="pdf")
            pages = []
            for page in pdf:
                pix = page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                pages.append(pytesseract.image_to_string(img, lang=_ocr_language_config()[0], config=_ocr_language_config()[1]))
            return "\n".join(pages)
        img = Image.open(io.BytesIO(data))
        return pytesseract.image_to_string(img, lang=_ocr_language_config()[0], config=_ocr_language_config()[1])
    except Exception:
        return "[OCR недоступний: перевірте встановлення Tesseract та мовних пакетів ukr/rus/eng]"

def archive_members(path):
    """Yield (member_name, bytes) without extracting to disk; enforce conservative limits."""
    p = Path(path)
    max_member = 250 * 1024 * 1024
    total_limit = 2 * 1024 * 1024 * 1024
    total = 0
    count = 0
    suffix = p.name.lower()
    if suffix.endswith(".zip"):
        with zipfile.ZipFile(p) as z:
            for info in z.infolist():
                if info.is_dir(): continue
                count += 1
                if count > 20000: raise ValueError("Забагато файлів в архіві")
                if info.file_size > max_member: continue
                total += info.file_size
                if total > total_limit: raise ValueError("Перевищено ліміт розміру архіву")
                # Reject absolute paths and parent traversal
                if Path(info.filename).is_absolute() or ".." in Path(info.filename).parts: continue
                with z.open(info) as f: yield info.filename, f.read(max_member + 1)
    elif suffix.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz", ".gz", ".bz2", ".xz")):
        with tarfile.open(p, "r:*") as t:
            for info in t:
                if not info.isfile(): continue
                count += 1
                if count > 20000: raise ValueError("Забагато файлів в архіві")
                if info.size > max_member: continue
                total += info.size
                if total > total_limit: raise ValueError("Перевищено ліміт розміру архіву")
                if Path(info.name).is_absolute() or ".." in Path(info.name).parts: continue
                f = t.extractfile(info)
                if f: yield info.name, f.read(max_member + 1)
    elif suffix.endswith(".7z"):
        import py7zr
        with py7zr.SevenZipFile(p, mode="r") as z:
            names = z.getnames()
            if len(names) > 20000: raise ValueError("Забагато файлів в архіві")
            # py7zr requires extraction; use an isolated temporary directory.
            import tempfile, os
            with tempfile.TemporaryDirectory(prefix="dcc_7z_") as td:
                z.extractall(path=td)
                base = Path(td).resolve()
                for name in names:
                    q = (base / name).resolve()
                    if base not in q.parents or not q.is_file(): continue
                    if q.stat().st_size <= max_member:
                        total += q.stat().st_size
                        if total > total_limit: raise ValueError("Перевищено ліміт розміру архіву")
                        yield name, q.read_bytes()
    elif suffix.endswith(".rar"):
        import rarfile
        with rarfile.RarFile(p) as r:
            for info in r.infolist():
                if info.isdir(): continue
                count += 1
                if count > 20000: raise ValueError("Забагато файлів в архіві")
                if info.file_size > max_member: continue
                total += info.file_size
                if total > total_limit: raise ValueError("Перевищено ліміт розміру архіву")
                if Path(info.filename).is_absolute() or ".." in Path(info.filename).parts: continue
                with r.open(info) as f: yield info.filename, f.read(max_member + 1)
    else:
        return
