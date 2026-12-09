"""Text extraction (PDF/DOCX/TXT/CSV), cleaning and chunking."""
import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv"}


class DocumentError(ValueError):
    """Raised for unreadable / invalid documents (mapped to HTTP 4xx by the API)."""


@dataclass
class Segment:
    text: str
    page: int | None = None


@dataclass
class Piece:
    text: str
    page: int | None
    heading: str | None


def validate_signature(path: Path, ext: str) -> None:
    with open(path, "rb") as f:
        head = f.read(4096)
    if ext == ".pdf" and not head.startswith(b"%PDF"):
        raise DocumentError("File content is not a valid PDF")
    if ext == ".docx" and not zipfile.is_zipfile(path):
        raise DocumentError("File content is not a valid DOCX")
    if ext in {".txt", ".csv"} and b"\x00" in head:
        raise DocumentError("File looks binary, not plain text")


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # re-join words hyphenated across lines
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _decode(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf(path: Path) -> list[Segment]:
    import pymupdf

    segments = []
    with pymupdf.open(path) as doc:
        for number, page in enumerate(doc, 1):
            text = clean_text(page.get_text("text"))
            if text:
                segments.append(Segment(text, number))
    return segments


def _docx(path: Path) -> list[Segment]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    lines: list[str] = []
    for child in document.element.body.iterchildren():  # keeps paragraphs and tables in document order
        if child.tag.endswith("}p"):
            p = Paragraph(child, document)
            text = p.text.strip()
            if text:
                is_heading = p.style is not None and p.style.name.lower().startswith(("heading", "title"))
                lines.append(("## " if is_heading else "") + text)
        elif child.tag.endswith("}tbl"):
            for row in Table(child, document).rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
    text = clean_text("\n".join(lines))
    return [Segment(text)] if text else []


def _txt(path: Path) -> list[Segment]:
    text = clean_text(_decode(path))
    return [Segment(text)] if text else []


def _csv(path: Path) -> list[Segment]:
    text = _decode(path)
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise DocumentError("CSV needs a header row and at least one data row")
    header, body = rows[0], rows[1:]
    # One sentence-like line per row ("Date: ...; Holiday: ...") so each row is semantically searchable
    lines = ["; ".join(f"{h.strip()}: {v.strip()}" for h, v in zip(header, r) if v.strip()) for r in body]
    return [Segment(clean_text("\n".join(l for l in lines if l)))]


_EXTRACTORS = {".pdf": _pdf, ".docx": _docx, ".txt": _txt, ".csv": _csv}


def extract_segments(path: Path) -> list[Segment]:
    ext = path.suffix.lower()
    if ext not in _EXTRACTORS:
        raise DocumentError(f"Unsupported file type: {ext}")
    try:
        return _EXTRACTORS[ext](path)
    except DocumentError:
        raise
    except Exception as exc:  # corrupt files from third-party parsers
        raise DocumentError(f"Could not read {ext} file: {exc}") from exc


def _is_heading(line: str) -> bool:
    return line.startswith("#") or (line.isupper() and 3 <= len(line) <= 80)


def _units(text: str, size: int) -> list[tuple[str, str | None]]:
    """Split into (line, current_heading) units no longer than `size`."""
    units, heading = [], None
    for block in text.split("\n"):
        block = block.strip()
        if not block:
            continue
        if _is_heading(block):
            heading = block.lstrip("# ").strip()[:255]
        for sent in ([block] if len(block) <= size else re.split(r"(?<=[.!?])\s+", block)):
            while len(sent) > size:
                units.append((sent[:size], heading))
                sent = sent[size:]
            if sent:
                units.append((sent, heading))
    return units


def chunk_segments(segments: list[Segment], size: int, overlap: int) -> list[Piece]:
    """Greedy paragraph-aware packing with overlap; each chunk keeps its section heading for context."""
    pieces: list[Piece] = []

    def flush(cur: list[tuple[str, str | None]], page: int | None) -> None:
        heading = cur[0][1]
        body = "\n".join(t for t, _ in cur)
        if heading and not cur[0][0].lstrip("# ").startswith(heading):
            body = f"Section: {heading}\n{body}"
        pieces.append(Piece(body, page, heading))

    for seg in segments:
        cur: list[tuple[str, str | None]] = []
        cur_len = 0
        for unit in _units(seg.text, size):
            if cur and cur_len + len(unit[0]) + 1 > size:
                flush(cur, seg.page)
                tail, tail_len = [], 0
                for prev in reversed(cur):
                    if tail_len + len(prev[0]) > overlap:
                        break
                    tail.insert(0, prev)
                    tail_len += len(prev[0]) + 1
                cur, cur_len = tail, tail_len
            cur.append(unit)
            cur_len += len(unit[0]) + 1
        if cur:
            flush(cur, seg.page)
    return pieces
