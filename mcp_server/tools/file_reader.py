from pathlib import Path
from typing import Any

from pypdf import PdfReader

from mcp_server.tools.errors import ToolInputError

ALLOWED_EXTENSIONS = (".txt", ".md", ".pdf")
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_CHARACTERS = 30000
MAX_PDF_PAGES = 100


def resolve_document_path(filename: str, data_directory: Path) -> Path:
    name = filename.strip()
    if not name:
        raise ToolInputError("No filename was provided.")
    if any(character in name for character in ("/", "\\", ":", "\x00")) or name.startswith("."):
        raise ToolInputError("Access denied. Provide a plain filename from the data directory.")
    root = data_directory.resolve()
    path = (root / name).resolve()
    if path.parent != root:
        raise ToolInputError("Access denied. The file is outside the data directory.")
    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ToolInputError("Unsupported file type. Use TXT, MD or PDF.")
    if not path.is_file():
        raise ToolInputError(f"The document '{name}' was not found.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ToolInputError("The document is too large to read.")
    return path


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError as error:
        raise ToolInputError("The document is unreadable. Save it with UTF-8 encoding.") from error
    if "\x00" in text:
        raise ToolInputError("The document appears to be a binary file.")
    return text


def _read_pdf(path: Path) -> tuple[str, int]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ToolInputError("The PDF is password protected.")
        page_count = len(reader.pages)
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES]]
    except ToolInputError:
        raise
    except Exception as error:
        raise ToolInputError("The PDF is damaged or unreadable.") from error
    return "\n\n".join(pages), page_count


def read_document(filename: str, data_directory: Path) -> dict[str, Any]:
    path = resolve_document_path(filename, data_directory)
    page_count = None
    if path.suffix.lower() == ".pdf":
        text, page_count = _read_pdf(path)
    else:
        text = _read_text(path)
    text = text.strip()
    if not text:
        raise ToolInputError("The document contains no extractable text. Scanned PDFs are not supported.")
    truncated = len(text) > MAX_CHARACTERS or (page_count or 0) > MAX_PDF_PAGES
    return {
        "filename": path.name,
        "file_type": path.suffix.lower().lstrip("."),
        "pages": page_count,
        "total_characters": len(text),
        "truncated": truncated,
        "text": text[:MAX_CHARACTERS],
    }
