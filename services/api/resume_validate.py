"""Bounded, isolated document structure validation. No text extraction."""
import io
import logging
import sys
import zipfile

from defusedxml import ElementTree
from pypdf import PdfReader

from .resume_storage import MAX_BYTES

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_EXPANDED = 50 * 1024 * 1024
BAD_PDF_KEYS = {"/OpenAction", "/AA", "/JS", "/JavaScript", "/Launch", "/EmbeddedFiles",
                "/RichMedia", "/AcroForm", "/XFA", "/URI", "/GoToR", "/SubmitForm",
                "/ImportData", "/EmbeddedFile", "/Filespec", "/A"}


def validate_pdf(data):
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise ValueError("Invalid PDF")
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
        raise ValueError("Unsupported PDF")
    seen = set()
    count = 0

    def visit(obj, depth=0):
        nonlocal count
        if depth > 64:
            raise ValueError("PDF nesting")
        if hasattr(obj, "idnum") and hasattr(obj, "get_object"):
            key = (obj.idnum, obj.generation)
            if key in seen:
                return
            seen.add(key)
            obj = obj.get_object()
        count += 1
        if count > 50000:
            raise ValueError("PDF complexity")
        if isinstance(obj, dict):
            if BAD_PDF_KEYS.intersection(obj):
                raise ValueError("Active PDF content")
            for value in obj.values():
                visit(value, depth + 1)
        elif isinstance(obj, list):
            for value in obj:
                visit(value, depth + 1)

    visit(reader.trailer)


def validate_docx(data):
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid DOCX")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if not 1 <= len(entries) <= 1000 or sum(i.file_size for i in entries) > MAX_EXPANDED:
            raise ValueError("Archive limits")
        names = set()
        total = 0
        roots = {}
        for info in entries:
            name = info.filename
            lower = name.lower()
            if (name in names or "\\" in name or name.startswith("/") or
                any(part in ("", ".", "..") for part in name.rstrip("/").split("/")) or
                ":" in name or info.flag_bits & 1 or
                any(x in lower for x in ("vbaproject", "/embeddings/", "/activex/", "macros")) or
                (not info.is_dir() and not lower.endswith((".xml", ".rels", ".png", ".jpg", ".jpeg")))):
                raise ValueError("Unsafe archive")
            names.add(name)
            if info.is_dir():
                continue
            with z.open(info) as f:
                content = f.read(MAX_EXPANDED - total + 1)
            total += len(content)
            if total > MAX_EXPANDED or len(content) != info.file_size:
                raise ValueError("Archive expansion")
            if lower.endswith((".xml", ".rels")):
                root = ElementTree.fromstring(content)
                roots[name] = root
                for node in root.iter():
                    if node.attrib.get("TargetMode", "").lower() == "external":
                        raise ValueError("External relationship")
                    if "macroenabled" in node.attrib.get("ContentType", "").lower():
                        raise ValueError("Macro content")
                    target = node.attrib.get("Target", "")
                    if target and ("\\" in target or ":" in target or
                                   ".." in target.split("/") or target.startswith("/")):
                        raise ValueError("Unsafe relationship")
        if not {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}.issubset(names):
            raise ValueError("Missing DOCX parts")
        if roots["word/document.xml"].tag != "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document":
            raise ValueError("Invalid document structure")
        types = roots["[Content_Types].xml"]
        if not any(n.attrib.get("PartName") == "/word/document.xml" and
                   n.attrib.get("ContentType") == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
                   for n in types):
            raise ValueError("Invalid document content type")
        rels = roots["_rels/.rels"]
        if not any(n.attrib.get("Target") == "word/document.xml" and
                   n.attrib.get("Type") == "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
                   for n in rels):
            raise ValueError("Invalid document relationship")


def validate(data, media):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Size")
    if media == PDF:
        validate_pdf(data)
    elif media == DOCX:
        validate_docx(data)
    else:
        raise ValueError("Media")


def main():
    # Resource limits supplement the parent timeout on Linux containers.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    except ImportError:
        pass
    logging.disable(logging.CRITICAL)
    try:
        validate(sys.stdin.buffer.read(MAX_BYTES + 1), sys.argv[1])
    except Exception:  # noqa: BLE001 - untrusted parser failures must fail closed
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
