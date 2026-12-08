from pathlib import Path
from shutil import copyfileobj
from typing import Protocol
from uuid import uuid4

from app.config import Settings


class VideoStorage(Protocol):
    def save(self, source: Path) -> str: ...

    def remove(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def save(self, source: Path) -> str:
        self.directory.mkdir(parents=True, exist_ok=True)
        key = f"{uuid4().hex}.mp4"
        destination = self.directory / key
        created = False
        try:
            with source.open("rb") as source_file, destination.open("xb") as target_file:
                created = True
                copyfileobj(source_file, target_file)
        except BaseException:
            if created:
                self.remove(key)
            raise
        return key

    def remove(self, key: str) -> None:
        (self.directory / key).unlink(missing_ok=True)


def get_video_storage(settings: Settings) -> VideoStorage:
    if settings.storage_backend != "local":
        raise ValueError("STORAGE_BACKEND must be local.")
    return LocalStorage(settings.video_dir)
