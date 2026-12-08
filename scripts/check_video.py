import argparse
import json
import math
import struct
import subprocess
from pathlib import Path


CONVERSION_COMMAND = "ffmpeg -i input.mov -c:v libx264 -c:a aac -movflags +faststart output.mp4"


class VideoValidationError(ValueError):
    pass


class FFprobeUnavailableError(RuntimeError):
    pass


def has_faststart_mp4(path: Path) -> bool:
    file_size = path.stat().st_size
    has_mp4_brand = False
    has_metadata = False
    with path.open("rb") as file:
        while file.tell() + 8 <= file_size:
            start = file.tell()
            header = file.read(8)
            if len(header) != 8:
                return False
            size, box = struct.unpack(">I4s", header)
            if size == 1:
                extended_size = file.read(8)
                if len(extended_size) != 8:
                    return False
                size = int.from_bytes(extended_size, "big")
            elif size == 0:
                size = file_size - start

            header_size = file.tell() - start
            if size < header_size or start + size > file_size:
                return False
            if box == b"ftyp":
                brand = file.read(4) if size >= header_size + 8 else b""
                has_mp4_brand = len(brand) == 4 and brand not in {b"qt  ", b"M4A "}
                has_mp4_brand = has_mp4_brand and not brand.startswith((b"3gp", b"3g2", b"mj"))
            elif box == b"moov":
                has_metadata = True
            elif box == b"mdat":
                return has_mp4_brand and has_metadata and size > header_size
            file.seek(start + size)
    return False


def check_video(path: Path) -> float:
    if not path.is_file():
        raise VideoValidationError("Video file was not found.")
    if not has_faststart_mp4(path):
        raise VideoValidationError("Expected an MP4 with its moov box before the media data.")

    try:
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,codec_name:stream_disposition=attached_pic:format=format_name,duration",
                "-of", "json", "-i", str(path.resolve()),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError as error:
        raise FFprobeUnavailableError(
            "FFprobe was not found on PATH. If FFmpeg is installed, reopen your terminal."
        ) from error
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise VideoValidationError("FFprobe could not read the video.") from error

    metadata = json.loads(probe.stdout)
    container = metadata.get("format", {})
    if "mp4" not in container.get("format_name", "").split(","):
        raise VideoValidationError("Expected an MP4 container.")
    streams = [
        stream for stream in metadata.get("streams", [])
        if not stream.get("disposition", {}).get("attached_pic")
    ]
    for kind, codec in (("video", "h264"), ("audio", "aac")):
        codecs = {stream.get("codec_name") for stream in streams if stream.get("codec_type") == kind}
        if codecs != {codec}:
            raise VideoValidationError("Expected H.264 video and AAC audio.")
    try:
        duration = float(container["duration"])
    except (KeyError, TypeError, ValueError) as error:
        raise VideoValidationError("Could not determine the video duration.") from error
    if not math.isfinite(duration) or duration <= 0:
        raise VideoValidationError("Expected a positive video duration.")
    return duration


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
