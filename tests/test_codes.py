import re
from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from app import codes
from app.db import Base, create_database_engine
from app.models import QRCode, Video


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_database_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def test_codes_have_valid_format_and_are_distinct(session: Session) -> None:
    generated = [codes.generate_code(session) for _ in range(2_000)]

    assert all(re.fullmatch(r"[A-Za-z0-9_-]{8}", code) for code in generated)
    assert len(set(generated)) == len(generated)


def test_generator_retries_when_code_exists(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = Video(title="Example", file_path="example.mp4", duration_sec=1.5)
    session.add(video)
    session.flush()
    session.add(QRCode(code="taken123", video_id=video.id, is_active=False))
    session.flush()
    candidates = iter(["taken123", "fresh_-1"])
    monkeypatch.setattr(codes.secrets, "token_urlsafe", lambda _nbytes: next(candidates))

    assert codes.generate_code(session) == "fresh_-1"
