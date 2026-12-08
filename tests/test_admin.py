import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.db import Base, create_database_engine, get_session
from app.main import app
from app.models import QRCode, Scan, Video

TOKEN = "local-test-token-892e02a87914d3c26a2de9b3"


@pytest.fixture
def admin_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        first = Video(title="First clip", file_path="first.mp4", duration_sec=1)
        second = Video(title="Second clip", file_path="second.mp4", duration_sec=1)
        session.add_all([first, second])
        session.flush()
        session.add(QRCode(code="active01", video_id=first.id))
        session.flush()
        session.add(Scan(code="active01"))

    def test_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app.state.settings, "admin_token", SecretStr(TOKEN))
    monkeypatch.setattr(app.state.settings, "video_dir", tmp_path / "videos")
    monkeypatch.setattr(app.state.settings, "env", "development")
    monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()


def sign_in(client: TestClient) -> str:
    login = client.post("/admin/login", data={"token": TOKEN}, follow_redirects=False)
    assert login.status_code == 303, login.text
    assert "httponly" in login.headers["set-cookie"].lower()
    dashboard = client.get("/admin")
    assert dashboard.status_code == 200
    csrf = re.search(r'name="csrf" value="([^"]+)"', dashboard.text)
    assert csrf is not None
    return csrf.group(1)


def test_admin_requires_sign_in(admin_client: TestClient) -> None:
    client = admin_client
    assert client.get("/admin").status_code == 401
    assert client.post("/admin/login", data={"token": "wrong"}).status_code == 401
    assert client.get("/admin/codes/active01/qr/png").status_code == 401
    for path in ("/upload", "/codes/active01/status", "/codes/active01/reassign"):
        assert client.post("/admin" + path).status_code == 401


def test_admin_manages_existing_codes(admin_client: TestClient) -> None:
    client = admin_client
    csrf = sign_in(client)
    dashboard = client.get("/admin").text
    assert "First clip" in dashboard and "Second clip" in dashboard
    assert "1 scan</p>" in dashboard
    assert client.get("/admin/codes/active01/qr/png").content.startswith(b"\x89PNG")
    assert "<svg" in client.get("/admin/codes/active01/qr/svg").text

    status = "/admin/codes/active01/status"
    assert client.post(status, data={"active": "false"}).status_code == 403
    assert client.post(status, data={"active": "false", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert client.get("/v/active01").status_code == 404
    assert client.post(status, data={"active": "true", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert "First clip" in client.get("/v/active01").text
    changed = client.post(
        "/admin/codes/active01/reassign", data={"video_id": "2", "csrf": csrf},
        follow_redirects=False,
    )
    assert changed.status_code == 303
    assert "Second clip" in client.get("/v/active01").text


def test_upload_rejects_invalid_and_oversized_video(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = sign_in(admin_client)
    monkeypatch.setattr(app.state.settings, "max_upload_bytes", 16)
    for content, expected in ((b"fake", 422), (bytes(17), 413), (bytes(70_000), 413)):
        response = admin_client.post(
            "/admin/upload", data={"title": "Invalid", "csrf": csrf},
            files={"video": ("example.mp4", content, "video/mp4")},
        )
        assert response.status_code == expected

    unsupported = admin_client.post(
        "/admin/upload", data={"title": "Invalid", "csrf": csrf},
        files={"video": ("example.txt", b"fake", "video/mp4")},
    )
    assert unsupported.status_code == 415
    assert not app.state.settings.video_dir.exists()


def test_admin_upload_registers_a_playable_video(admin_client: TestClient, tmp_path: Path) -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe are needed for the upload integration test")
    source = tmp_path / "input.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=64x64:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1",
         "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(source)],
        check=True,
    )
    csrf = sign_in(admin_client)
    with source.open("rb") as video:
        uploaded = admin_client.post(
            "/admin/upload", data={"title": "Uploaded video", "csrf": csrf},
            files={"video": ("../input.mp4", video, "video/mp4")}, follow_redirects=False,
        )
    assert uploaded.status_code == 303, uploaded.text
    dashboard = admin_client.get("/admin").text
    assert "Uploaded video" in dashboard
    [code] = [code for code in re.findall(r"<code>([\w-]{8})</code>", dashboard) if code != "active01"]
    assert (tmp_path / "qr_out" / f"{code}.png").is_file()
    response = admin_client.get(f"/v/{code}")
    assert response.status_code == 200
    stored = re.search(r'src="(/media/[0-9a-f]{32}\.mp4)"', response.text)
    assert stored is not None
    assert admin_client.get(stored.group(1)).content == source.read_bytes()
