import pytest

from mcp_server.tools.errors import ToolInputError
from mcp_server.tools.file_reader import MAX_CHARACTERS, read_document
from tests.helpers import build_pdf


@pytest.mark.parametrize("name", ["a.txt", "b.md"])
def test_reads_text_documents(tmp_path, name):
    (tmp_path / name).write_text("Hello NEXUS", encoding="utf-8")
    assert read_document(name, tmp_path)["text"] == "Hello NEXUS"


def test_reads_pdf(tmp_path):
    build_pdf(tmp_path / "report.pdf", "Quarterly report for NEXUS")
    result = read_document("report.pdf", tmp_path)
    assert "Quarterly report" in result["text"]
    assert result["pages"] == 1


def test_long_documents_are_truncated(tmp_path):
    (tmp_path / "long.txt").write_text("a" * (MAX_CHARACTERS + 10), encoding="utf-8")
    result = read_document("long.txt", tmp_path)
    assert result["truncated"] and len(result["text"]) == MAX_CHARACTERS


@pytest.mark.parametrize("name", ["../secret.txt", "..\\secret.txt", "/etc/passwd", "C:\\x.txt", ".env", "sub/a.txt", ""])
def test_traversal_is_blocked(tmp_path, name):
    (tmp_path.parent / "secret.txt").write_text("secret", encoding="utf-8")
    with pytest.raises(ToolInputError):
        read_document(name, tmp_path)


def test_symlink_outside_directory_is_blocked(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    try:
        (data / "link.txt").symlink_to(tmp_path / "secret.txt")
    except OSError:
        pytest.skip("Symbolic links are not permitted on this system")
    with pytest.raises(ToolInputError, match="Access denied"):
        read_document("link.txt", data)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("empty.txt", b"   ", "no extractable text"),
        ("binary.txt", b"abc\x00def", "binary"),
        ("bad.txt", b"\xff\x00\xfa\x81", "unreadable|binary"),
        ("broken.pdf", b"%PDF-1.4 broken", "damaged|no extractable"),
        ("script.py", b"print(1)", "Unsupported"),
    ],
)
def test_bad_documents(tmp_path, name, content, message):
    (tmp_path / name).write_bytes(content)
    with pytest.raises(ToolInputError, match=message):
        read_document(name, tmp_path)


def test_missing_document(tmp_path):
    with pytest.raises(ToolInputError, match="not found"):
        read_document("none.txt", tmp_path)
