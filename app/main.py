from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.admin import router as admin_router
from app.config import Settings
from app.db import get_session
from app.http import HTTPMiddleware
from app.models import QRCode, Scan, Video
from app.storage import get_video_storage

app_dir = Path(__file__).resolve().parent
app = FastAPI(title="QR Video")
app.state.settings = Settings()
limiter = Limiter(key_func=get_remote_address, key_style="endpoint")
app.state.limiter = limiter
app.mount("/static", StaticFiles(directory=app_dir / "static"), name="static")
templates = Jinja2Templates(directory=app_dir / "templates")
app.state.templates = templates
app.add_middleware(HTTPMiddleware)
app.include_router(admin_router)


DatabaseSession = Annotated[Session, Depends(get_session, scope="function")]


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, error: StarletteHTTPException) -> Response:
    if error.status_code == 500:
        return templates.TemplateResponse(
            request, "server_error.html", status_code=500, headers={"Cache-Control": "no-store"}
        )
    if error.status_code == 404 and request.scope.get("endpoint") is None:
        return templates.TemplateResponse(
            request, "not_found.html", status_code=404, headers={"Cache-Control": "no-store"}
        )
    return await http_exception_handler(request, error)


@app.exception_handler(RateLimitExceeded)
def too_many_requests(request: Request, _error: RateLimitExceeded) -> Response:
    return templates.TemplateResponse(request, "rate_limited.html", status_code=429)


def browser_family(user_agent: str) -> str | None:
    if not user_agent:
        return None

    # Keep a broad browser label and discard the raw header and its version or device details.
    for family, markers in (
        ("Edge", ("Edg/", "EdgA/", "EdgiOS/")),
        ("Opera", ("OPR/", "OPT/")),
        ("Samsung Internet", ("SamsungBrowser/",)),
        ("Firefox", ("Firefox/", "FxiOS/")),
        ("Chrome", ("Chrome/", "CriOS/", "Chromium/")),
        ("Safari", ("Safari/",)),
    ):
        if any(marker in user_agent for marker in markers):
            return family
    return "Other"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v/{code}", response_class=HTMLResponse)
@limiter.limit("60/minute")
def player(request: Request, code: str, session: DatabaseSession) -> Response:
    video = session.scalar(
        select(Video).join(QRCode).where(QRCode.code == code, QRCode.is_active.is_(True))
    )
    if video is None:
        return templates.TemplateResponse(
            request, "not_found.html", status_code=404, headers={"Cache-Control": "no-store"}
        )
    response = templates.TemplateResponse(
        request,
        "player.html",
        {"title": video.title, "media_url": request.url_for("media", file=video.file_path).path},
        headers={"Cache-Control": "no-store"},
    )
    session.add(Scan(code=code, user_agent=browser_family(request.headers.get("user-agent", ""))))
    session.commit()
    return response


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
