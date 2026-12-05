import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.models.schemas import DocumentInfo
from mcp_server.tools.errors import ToolInputError
from mcp_server.tools.file_reader import ALLOWED_EXTENSIONS, resolve_document_path

CHUNK_BYTES = 64 * 1024
TEXT_MIME_TYPES = {"text/plain", "text/markdown", "text/x-markdown", "application/octet-stream", ""}
ALLOWED_MIME_TYPES = {
    ".pdf": {"application/pdf", "application/x-pdf", "application/octet-stream", ""},
    ".txt": TEXT_MIME_TYPES,
    ".md": TEXT_MIME_TYPES,
}
RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}


class DocumentService:
    def __init__(self, data_directory: Path, max_upload_mb: int) -> None:
        self.directory = data_directory
        self.max_bytes = max_upload_mb * 1024 * 1024
        self._max_megabytes = max_upload_mb
        self.directory.mkdir(parents=True, exist_ok=True)

    def list_documents(self) -> list[DocumentInfo]:
        files = [
            path
            for path in self.directory.iterdir()
            if path.is_file() and path.suffix.lower() in ALLOWED_EXTENSIONS and not path.name.startswith(".")
        ]
        files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        return [_describe(path) for path in files]

    async def save(self, upload: UploadFile) -> DocumentInfo:
        name = sanitize_filename(upload.filename or "")
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Unsupported file type. Upload a PDF, TXT or MD document.")
        content_type = (upload.content_type or "").split(";")[0].strip().lower()
        if content_type not in ALLOWED_MIME_TYPES[suffix]:
            raise HTTPException(415, f"The content type '{content_type}' does not match a {suffix} document.")
        content = await self._read_limited(upload)
        _check_content(content, suffix)
        path = self._available_path(name)
        path.write_bytes(content)
        return _describe(path)

    def delete(self, filename: str) -> None:
        try:
            path = resolve_document_path(filename, self.directory)
        except ToolInputError as error:
            raise HTTPException(404, str(error)) from error
        path.unlink()

    async def _read_limited(self, upload: UploadFile) -> bytes:
        content = bytearray()
        while chunk := await upload.read(CHUNK_BYTES):
            content.extend(chunk)
            if len(content) > self.max_bytes:
                raise HTTPException(413, f"The file is larger than {self._max_megabytes} MB.")
        if not content:
            raise HTTPException(400, "The file is empty.")
        return bytes(content)

    def _available_path(self, name: str) -> Path:
        candidate = self.directory / name
        stem, suffix = candidate.stem, candidate.suffix
        counter = 2
        while candidate.exists():
            candidate = self.directory / f"{stem}_{counter}{suffix}"
            counter += 1
        return candidate


def sanitize_filename(filename: str) -> str:
    base = filename.replace("\\", "/").split("/")[-1]
    suffix = Path(base).suffix.lower()
    stem = base[: len(base) - len(suffix)]
    stem = re.sub(r"[^\w\- ]+", "_", stem).strip(" _")[:80] or "document"
    if stem.lower() in RESERVED_NAMES:
        stem = f"{stem}_file"
    return f"{stem}{suffix}"


def _check_content(content: bytes, suffix: str) -> None:
    if suffix == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(415, "The file is not a valid PDF.")
        return
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise HTTPException(415, "The text file must use UTF-8 encoding.") from error
    if "\x00" in text:
        raise HTTPException(415, "The file appears to be binary.")


def _describe(path: Path) -> DocumentInfo:
    stats = path.stat()
    return DocumentInfo(
        filename=path.name,
        file_type=path.suffix.lower().lstrip("."),
        size_bytes=stats.st_size,
        uploaded_at=datetime.fromtimestamp(stats.st_mtime, timezone.utc).isoformat(timespec="seconds"),
    )
