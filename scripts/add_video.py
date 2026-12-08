import argparse
import sys
from contextlib import ExitStack
from pathlib import Path

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

# Allow the documented direct invocation as well as python -m scripts.add_video.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.codes import generate_code
from app.config import Settings
from app.db import SessionLocal
from app.models import QRCode, Video
from app.qr import render_qr_images, video_url
from app.storage import get_video_storage
from scripts.check_video import (
    CONVERSION_COMMAND,
    FFprobeUnavailableError,
    VideoValidationError,
    check_video,
)


def insert_qr_code(session: Session, video_id: int) -> str:
    while True:
        code = generate_code(session)
        try:
            with session.begin_nested():
                session.add(QRCode(code=code, video_id=video_id))
        except IntegrityError:
            # Another registration can insert the candidate before this transaction does.
            if session.get(QRCode, code) is None:
                raise
        else:
            return code


def add_video(title: str, source: Path) -> tuple[str, str]:
    title = title.strip()
    if not title:
        raise ValueError("Enter a video title.")
    duration = check_video(source)
    settings = Settings()
    storage = get_video_storage(settings)
    qr_directory = Path("qr_out")

    with ExitStack() as cleanup:
        key = storage.save(source)
        cleanup.callback(storage.remove, key)
        with SessionLocal.begin() as session:
            video = Video(title=title, file_path=key, duration_sec=duration)
            session.add(video)
            session.flush()
            code = insert_qr_code(session, video.id)
            url = video_url(settings.base_url, code)

            qr_directory.mkdir(parents=True, exist_ok=True)
            for extension, content in render_qr_images(url).items():
                path = qr_directory / f"{code}.{extension}"
                with path.open("xb") as output:
                    cleanup.callback(path.unlink, missing_ok=True)
                    output.write(content)
        cleanup.pop_all()
    return code, url


def main() -> None:
    parser = argparse.ArgumentParser(description="Register a video and generate its QR code.")
    parser.add_argument("title")
    parser.add_argument("video", type=Path)
    args = parser.parse_args()
    try:
        code, url = add_video(args.title, args.video)
    except FFprobeUnavailableError as error:
        parser.exit(1, f"{error}\n")
    except VideoValidationError as error:
        parser.exit(1, f"{error}\nConvert with:\n{CONVERSION_COMMAND}\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except OSError:
        parser.exit(1, "Could not read the video or write the output files. Check paths and permissions.\n")
    except SQLAlchemyError:
        parser.exit(1, "Could not register the video. Check that the database is available and migrated.\n")
    print(f"Code: {code}")
    print(f"URL: {url}")
    print(f"QR images: qr_out/{code}.png and qr_out/{code}.svg")


if __name__ == "__main__":
    main()
