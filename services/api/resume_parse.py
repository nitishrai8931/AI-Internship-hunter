"""Resource-limited document parser. Run only inside the network-disabled sandbox."""
import io
import json
import logging
import sys
import unicodedata
import zipfile

from defusedxml import ElementTree
from pypdf import PdfReader

from .resume_storage import MAX_BYTES
from .resume_validate import DOCX, PDF, validate

MAX_TEXT = 200_000
MAX_BLOCKS = 2_000
MAX_BLOCK_TEXT = 12_000
MAX_RESULT = 2 * 1024 * 1024
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Blocks:
    def __init__(self):
        self.items = []
        self.total = 0
        self.partial = False

    def add(self, value, kind, page=None, paragraph=None, table=None, row=None, cell=None):
        value = "".join(c for c in value if c in "\n\t" or unicodedata.category(c) != "Cc").strip()
        if not value:
            return
        for start in range(0, len(value), MAX_BLOCK_TEXT):
            if len(self.items) >= MAX_BLOCKS or self.total >= MAX_TEXT:
                self.partial = True
                return
            part = value[start:start + min(MAX_BLOCK_TEXT, MAX_TEXT - self.total)]
            self.items.append({"ordinal": len(self.items) + 1, "kind": kind, "text": part,
                               "page": page, "paragraph": paragraph, "table": table,
                               "row": row, "cell": cell})
            self.total += len(part)
            if len(part) < min(MAX_BLOCK_TEXT, len(value) - start):
                self.partial = True

    def result(self):
        return {"status": "partial" if self.partial else "completed", "blocks": self.items}


def parse_pdf(data, blocks):
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
        raise ValueError("Unsupported PDF")
    for page_no, page in enumerate(reader.pages, 1):
        value = page.extract_text() or ""
        if not value.strip():
            blocks.partial = True
        for paragraph in value.split("\n\n"):
            blocks.add(paragraph, "text", page=page_no)


def paragraph_text(element):
    parts = []
    for node in element.iter():
        if node.tag == W + "t":
            parts.append(node.text or "")
        elif node.tag == W + "tab":
            parts.append("\t")
        elif node.tag in (W + "br", W + "cr"):
            parts.append("\n")
    return "".join(parts)


def parse_docx(data, blocks):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    body = root.find(W + "body")
    if body is None:
        raise ValueError("Missing document body")
    paragraph = 0
    table = 0
    for element in body:
        if element.tag == W + "p":
            paragraph += 1
            blocks.add(paragraph_text(element), "paragraph", paragraph=paragraph)
        elif element.tag == W + "tbl":
            table += 1
            for row_no, tr in enumerate(element.findall(W + "tr"), 1):
                for cell_no, tc in enumerate(tr.findall(W + "tc"), 1):
                    for p in tc:
                        if p.tag == W + "p":
                            paragraph += 1
                            blocks.add(paragraph_text(p), "table_cell", paragraph=paragraph,
                                       table=table, row=row_no, cell=cell_no)
                        elif p.tag != W + "tcPr":
                            blocks.partial = True
        elif element.tag != W + "sectPr":
            blocks.partial = True


def parse(data, media):
    validate(data, media)
    blocks = Blocks()
    if media == PDF:
        parse_pdf(data, blocks)
    elif media == DOCX:
        parse_docx(data, blocks)
    else:
        raise ValueError("Unsupported media")
    if not blocks.items:
        blocks.partial = True
    return blocks.result()


def child():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_RESULT, MAX_RESULT))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    logging.disable(logging.CRITICAL)
    try:
        result = parse(sys.stdin.buffer.read(MAX_BYTES + 1), sys.argv[1])
    except Exception:  # noqa: BLE001 - untrusted parser errors are deliberately opaque
        result = {"status": "unsupported", "blocks": []}
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_RESULT:
        encoded = b'{"status":"unsupported","blocks":[]}'
    sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    child()
