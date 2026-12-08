import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from xml.etree import ElementTree

import pytest
from PIL import Image

from scripts.check_video import CONVERSION_COMMAND


def test_register_faststart_mp4(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe are needed for the CLI integration test")

    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "source clip.mp4"
    late_metadata = tmp_path / "late.mp4"
    database = tmp_path / "test.db"
    videos = tmp_path / "videos"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{database.as_posix()}",
        "VIDEO_DIR": str(videos),
        "STORAGE_BACKEND": "local",
        "BASE_URL": "http://192.0.2.2:8000/",
    }

    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=64x64:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1",
         "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(source)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(source), "-c", "copy", str(late_metadata)],
        check=True,
    )
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True)
    checked = subprocess.run(
        [sys.executable, str(root / "scripts" / "check_video.py"), str(source)],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=True,
    )
    assert "Valid H.264/AAC faststart MP4" in checked.stdout

    command = [sys.executable, str(root / "scripts" / "add_video.py"), "Test clip"]
    rejected = subprocess.run(
        [*command, str(late_metadata)], cwd=tmp_path, env=env, capture_output=True, text=True,
    )
    assert rejected.returncode == 1
    assert CONVERSION_COMMAND in rejected.stderr

    result = subprocess.run(
        [*command, str(source)], cwd=tmp_path, env=env, capture_output=True, text=True, check=True,
    )
    with closing(sqlite3.connect(database)) as connection:
        [(code, key, duration)] = connection.execute(
            "SELECT code, file_path, duration_sec FROM qr_codes JOIN videos ON videos.id = video_id"
        ).fetchall()
    assert 0.9 <= duration <= 1.1
    assert (videos / key).read_bytes() == source.read_bytes()
    assert f"URL: http://192.0.2.2:8000/v/{code}" in result.stdout

    qr_dir = tmp_path / "qr_out"
    with Image.open(qr_dir / f"{code}.png") as image:
        assert image.format == "PNG"
        image.verify()
    assert ElementTree.parse(qr_dir / f"{code}.svg").getroot().tag.endswith("}svg")

    # Block QR output after the copy and database insert to exercise rollback.
    qr_dir.rename(tmp_path / "saved_qr")
    qr_dir.touch()
    failed = subprocess.run(
        [*command, str(source)], cwd=tmp_path, env=env, capture_output=True, text=True,
    )
    assert failed.returncode == 1
    assert list(videos.iterdir()) == [videos / key]
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT count(*) FROM qr_codes").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM videos").fetchone() == (1,)
