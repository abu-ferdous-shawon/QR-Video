from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import Base, create_database_engine
from app.main import app, get_session
from app.models import QRCode, Video


VIDEO_FILE = f"{'a' * 32}.mp4"
UNREGISTERED_FILE = f"{'b' * 32}.mp4"
MISSING_FILE = f"{'c' * 32}.mp4"
VIDEO_BYTES = bytes(range(256))


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        video = Video(title="Test <clip>", file_path=VIDEO_FILE, duration_sec=2)
        session.add(video)
        session.add(Video(title="Missing", file_path=MISSING_FILE, duration_sec=2))
        session.flush()
        session.add_all([
            QRCode(code="active01", video_id=video.id),
            QRCode(code="paused01", video_id=video.id, is_active=False),
        ])

    def test_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    video_dir = tmp_path / "videos"
    video_dir.mkdir()
    (video_dir / VIDEO_FILE).write_bytes(VIDEO_BYTES)
    (video_dir / UNREGISTERED_FILE).write_bytes(VIDEO_BYTES)
    (tmp_path / ".env").write_text("PRIVATE_TEST_VALUE", encoding="utf-8")
    monkeypatch.setattr(app.state.settings, "video_dir", video_dir)
    monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()


def test_player_renders_active_video(client: TestClient) -> None:
    response = client.get("/v/active01")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "Test &lt;clip&gt;" in response.text
    assert "<video controls playsinline autoplay muted aria-label=" in response.text
    assert "<button" not in response.text
    assert f'src="/media/{VIDEO_FILE}"' in response.text
    assert client.get("/static/style.css").status_code == 200


@pytest.mark.parametrize("code", ["paused01", "zzzzzzzz"])
def test_inactive_and_unknown_codes_return_html_404(client: TestClient, code: str) -> None:
    response = client.get(f"/v/{code}")
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"
    assert "Video unavailable" in response.text


def test_media_supports_full_get_head_and_ranges(client: TestClient) -> None:
    path = f"/media/{VIDEO_FILE}"
    full = client.get(path)
    assert full.status_code == 200
    assert full.headers["content-type"] == "video/mp4"
    assert full.content == VIDEO_BYTES

    head = client.head(path)
    assert head.status_code == 200
    assert head.headers["accept-ranges"] == "bytes"
    assert head.headers["content-length"] == str(len(VIDEO_BYTES))
    assert head.content == b""

    partial = client.get(path, headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert partial.headers["content-range"] == "bytes 0-99/256"
    assert partial.content == VIDEO_BYTES[:100]

    unsatisfiable = client.get(path, headers={"Range": "bytes=256-"})
    assert unsatisfiable.status_code == 416


@pytest.mark.parametrize("path", [
    f"/media/{UNREGISTERED_FILE}",
    f"/media/{MISSING_FILE}",
    "/media/../.env",
    "/media/%2e%2e%2f.env",
    "/media/..%5c.env",
])
def test_media_returns_404_for_unavailable_or_unsafe_paths(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert "PRIVATE_TEST_VALUE" not in response.text
