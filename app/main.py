from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import SessionLocal
from app.models import QRCode, Video
from app.storage import get_video_storage

app_dir = Path(__file__).resolve().parent
app = FastAPI(title="QR Video")
app.state.settings = Settings()
app.mount("/static", StaticFiles(directory=app_dir / "static"), name="static")
templates = Jinja2Templates(directory=app_dir / "templates")


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


DatabaseSession = Annotated[Session, Depends(get_session, scope="function")]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v/{code}", response_class=HTMLResponse)
def player(request: Request, code: str, session: DatabaseSession) -> Response:
    video = session.scalar(
        select(Video).join(QRCode).where(QRCode.code == code, QRCode.is_active.is_(True))
    )
    if video is None:
        return templates.TemplateResponse(request, "not_found.html", status_code=404)
    return templates.TemplateResponse(
        request,
        "player.html",
        {"title": video.title, "media_url": request.url_for("media", file=video.file_path).path},
    )


@app.head("/media/{file}", include_in_schema=False, name="media_head")
@app.get("/media/{file}")
def media(request: Request, file: str, session: DatabaseSession) -> Response:
    video_id = session.scalar(select(Video.id).where(Video.file_path == file).limit(1))
    if video_id is not None:
        storage = get_video_storage(request.app.state.settings)
        response = storage.media_response(file)
        if response is not None:
            return response
    raise HTTPException(status_code=404, detail="Video file not found")
