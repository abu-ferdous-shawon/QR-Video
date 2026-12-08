import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.db import SessionLocal
from app.registration import add_video
from app.video_validation import CONVERSION_COMMAND, FFprobeUnavailableError, VideoValidationError


def main() -> None:
    parser = argparse.ArgumentParser(description="Register a video and generate its QR code.")
    parser.add_argument("title")
    parser.add_argument("video", type=Path)
    args = parser.parse_args()
    try:
        with SessionLocal() as session:
            code, url = add_video(session, Settings(), args.title, args.video)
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
