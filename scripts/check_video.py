import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.video_validation import (
    CONVERSION_COMMAND,
    FFprobeUnavailableError,
    VideoValidationError,
    check_video,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check an H.264/AAC faststart MP4.")
    parser.add_argument("video", type=Path)
    args = parser.parse_args()
    try:
        duration = check_video(args.video)
    except (FFprobeUnavailableError, OSError) as error:
        parser.exit(1, f"{error}\n")
    except VideoValidationError as error:
        parser.exit(1, f"{error}\nConvert with:\n{CONVERSION_COMMAND}\n")
    print(f"Valid H.264/AAC faststart MP4 ({duration:.2f} seconds).")


if __name__ == "__main__":
    main()
