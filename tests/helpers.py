from pathlib import Path

from fastapi.testclient import TestClient


def build_pdf(path: Path, text: str) -> None:
    content = f"BT /F1 14 Tf 40 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(document))
        document += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(document)
    document += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        document += b"%010d 00000 n \n" % offset
    document += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(document))


PASSWORD = "Orbit-pass-42"


def register(client, email: str = "asha@example.com", name: str = "Asha Rao", password: str = PASSWORD, remember: bool = False):
    return client.post("/api/auth/register", json={
        "full_name": name, "email": email, "password": password, "confirm_password": password, "remember": remember,
    })


def open_client(host: TestClient, **options) -> TestClient:
    client = TestClient(host.app, **options)
    client.portal = host.portal
    return client
