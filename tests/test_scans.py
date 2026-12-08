from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import Base, create_database_engine
from app.main import app, get_session
from app.models import QRCode, Scan, Video


@pytest.fixture
def scan_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        video = Video(title="Sample", file_path="sample.mp4", duration_sec=2)
        session.add(video)
        session.flush()
        session.add_all([
            QRCode(code="active01", video_id=video.id),
            QRCode(code="paused01", video_id=video.id, is_active=False),
        ])

    def test_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
    try:
        yield engine
    finally:
        engine.dispose()


def test_scan_logs_only_successful_player_loads(scan_database: Engine) -> None:
    with TestClient(app, client=("192.0.2.10", 5000)) as client:
        headers = {"User-Agent": "Mozilla/5.0 (Private test device) Chrome/123.4 Safari/537.36"}
        assert client.get("/v/active01", headers=headers).status_code == 200
        assert client.get("/v/active01", headers={"User-Agent": ""}).status_code == 200
        assert client.get("/v/paused01").status_code == 404
        assert client.get("/v/zzzzzzzz").status_code == 404

    with Session(scan_database) as session:
        scans = session.scalars(select(Scan).order_by(Scan.id)).all()
        assert [(scan.code, scan.user_agent) for scan in scans] == [
            ("active01", "Chrome"), ("active01", None),
        ]
        assert all(scan.scanned_at is not None for scan in scans)


def test_rate_limit_is_shared_across_codes_for_one_client(scan_database: Engine) -> None:
    with TestClient(app, client=("192.0.2.20", 5000)) as client:
        for index in range(60):
            assert client.get(f"/v/{index:08d}").status_code == 404

        blocked = client.get("/v/active01")
        assert blocked.status_code == 429
        assert "Too many requests" in blocked.text
        assert client.get("/health").status_code == 200

    with Session(scan_database) as session:
        assert session.scalars(select(Scan)).all() == []

    with TestClient(app, client=("192.0.2.21", 5000)) as client:
        assert client.get("/v/active01").status_code == 200
