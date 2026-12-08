import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import create_database_engine
from app.models import QRCode, Scan, Video


def test_initial_migration(tmp_path: Path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}"
    project_root = Path(__file__).resolve().parents[1]
    for args in (("upgrade", "head"), ("check",)):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=project_root,
            env={**os.environ, "DATABASE_URL": database_url},
            check=True,
        )

    engine = create_database_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version", "videos", "qr_codes", "scans",
        }
        with Session(engine) as session:
            video = Video(title="Example", file_path="example.mp4", duration_sec=1.5)
            session.add(video)
            session.flush()
            qr = QRCode(code="abcd1234", video_id=video.id)
            session.add(qr)
            session.flush()
            scan = Scan(code=qr.code)
            session.add(scan)
            session.flush()

            assert video.created_at is not None
            assert qr.is_active is True
            assert scan.scanned_at is not None

            session.add(Scan(code="missing1"))
            with pytest.raises(IntegrityError):
                session.flush()
    finally:
        engine.dispose()
