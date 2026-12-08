import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from itsdangerous import BadData, URLSafeTimedSerializer
from python_multipart.exceptions import MultipartParseError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import FormParser, MultiPartException, MultiPartParser

from app.db import get_session
from app.models import QRCode, Scan, Video
from app.qr import render_qr_images, video_url
from app.registration import add_video
from app.video_validation import FFprobeUnavailableError, VideoValidationError

router = APIRouter(prefix="/admin")
DatabaseSession = Annotated[Session, Depends(get_session, scope="function")]
COOKIE_NAME = "qr_admin"
SESSION_SECONDS = 8 * 60 * 60
FORM_LIMIT = 8 * 1024
MULTIPART_OVERHEAD = 64 * 1024
QR_MEDIA_TYPES = {"png": "image/png", "svg": "image/svg+xml"}


class FormTooLarge(MultiPartException):
    pass


async def limited_body(request: Request, limit: int) -> AsyncIterator[bytes]:
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise FormTooLarge("Upload or form exceeds the size limit.")
        yield chunk


@asynccontextmanager
async def read_form(request: Request, limit: int) -> AsyncIterator[FormData]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    body = limited_body(request, limit)
    try:
        if media_type == "multipart/form-data":
            form = await MultiPartParser(
                request.headers, body, max_files=1, max_fields=3, max_part_size=FORM_LIMIT
            ).parse()
        elif media_type == "application/x-www-form-urlencoded" and limit == FORM_LIMIT:
            form = await FormParser(request.headers, body).parse()
        else:
            raise HTTPException(415, "Unsupported form type.")
    except FormTooLarge as error:
        raise HTTPException(413, error.message) from error
    except (MultiPartException, MultipartParseError) as error:
        raise HTTPException(400, "Invalid form data.") from error

    try:
        yield form
    finally:
        await form.close()


def session_signer(request: Request) -> URLSafeTimedSerializer | None:
    token = request.app.state.settings.admin_token.get_secret_value()
    if not token or token == "replace-with-a-long-random-token":
        return None
    return URLSafeTimedSerializer(token, salt="qr-video-admin-session")


def session_csrf(request: Request) -> str | None:
    cookie = request.cookies.get(COOKIE_NAME)
    signer = session_signer(request)
    if cookie and signer:
        try:
            value = signer.loads(cookie, max_age=SESSION_SECONDS)
        except BadData:
            return None
        if isinstance(value, str):
            return value
    return None


def require_admin(request: Request) -> str:
    csrf = session_csrf(request)
    if csrf is None:
        raise HTTPException(401, "Admin sign-in required.")
    return csrf


AdminCsrf = Annotated[str, Depends(require_admin)]


def check_csrf(form: FormData, expected: str) -> None:
    candidate = form.get("csrf")
    if not isinstance(candidate, str) or not compare_digest(candidate.encode(), expected.encode()):
        raise HTTPException(403, "Reload the admin page and try again.")


async def admin_form(request: Request, csrf: AdminCsrf) -> AsyncIterator[FormData]:
    async with read_form(request, FORM_LIMIT) as form:
        check_csrf(form, csrf)
        yield form


async def upload_form(request: Request, csrf: AdminCsrf) -> AsyncIterator[FormData]:
    limit = request.app.state.settings.max_upload_bytes + MULTIPART_OVERHEAD
    async with read_form(request, limit) as form:
        check_csrf(form, csrf)
        yield form


def admin_page(
    request: Request, template: str, context: dict, status: int = 200
) -> Response:
    return request.app.state.templates.TemplateResponse(
        request, template, context, status_code=status, headers={"Cache-Control": "no-store"}
    )


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, session: DatabaseSession) -> Response:
    csrf = session_csrf(request)
    if csrf is None:
        return admin_page(request, "admin_login.html", {}, 401)

    scan_counts = (
        select(Scan.code, func.count().label("total")).group_by(Scan.code).subquery()
    )
    rows = session.execute(
        select(Video, QRCode, func.coalesce(scan_counts.c.total, 0))
        .outerjoin(QRCode, QRCode.video_id == Video.id)
        .outerjoin(scan_counts, scan_counts.c.code == QRCode.code)
        .order_by(Video.title, Video.id, QRCode.code)
    ).all()
    videos = session.scalars(select(Video).order_by(Video.title, Video.id)).all()
    return admin_page(request, "admin.html", {
        "csrf": csrf,
        "rows": rows,
        "videos": videos,
        "max_upload_bytes": request.app.state.settings.max_upload_bytes,
    })


@router.post("/login", response_class=HTMLResponse)
async def login(request: Request) -> Response:
    async with read_form(request, FORM_LIMIT) as form:
        candidate = form.get("token")
        settings = request.app.state.settings
        signer = session_signer(request)
        if signer is None or not isinstance(candidate, str) or not compare_digest(
            candidate.encode(), settings.admin_token.get_secret_value().encode()
        ):
            return admin_page(request, "admin_login.html", {"invalid": True}, 401)

    response = RedirectResponse("/admin", status_code=303, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        COOKIE_NAME, signer.dumps(token_urlsafe(32)),
        max_age=SESSION_SECONDS, path="/admin", httponly=True, samesite="strict",
        secure=settings.env == "production" or request.url.scheme == "https",
    )
    return response


@router.post("/upload")
def upload(
    request: Request, session: DatabaseSession, form: Annotated[FormData, Depends(upload_form)]
) -> Response:
    title, file = form.get("title"), form.get("video")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
        raise HTTPException(422, "Enter a video title of 1 to 200 characters.")
    if not isinstance(file, UploadFile) or not (file.filename or "").lower().endswith(".mp4"):
        raise HTTPException(415, "Choose an MP4 video.")
    settings = request.app.state.settings
    if file.size is None or file.size > settings.max_upload_bytes:
        raise HTTPException(413, "Video exceeds the upload size limit.")

    try:
        with TemporaryDirectory(prefix="qr-video-upload-") as directory:
            source = Path(directory) / "upload.mp4"
            with source.open("wb") as output:
                copyfileobj(file.file, output)
            add_video(session, settings, title, source)
    except VideoValidationError as error:
        raise HTTPException(422, str(error)) from error
    except FFprobeUnavailableError as error:
        raise HTTPException(503, str(error)) from error
    return RedirectResponse("/admin", status_code=303)


def find_code(session: Session, code: str) -> QRCode:
    qr = session.get(QRCode, code) if re.fullmatch(r"[A-Za-z0-9_-]{8}", code) else None
    if qr is None:
        raise HTTPException(404, "QR code not found.")
    return qr


@router.post("/codes/{code}/status")
def set_status(
    code: str, session: DatabaseSession, form: Annotated[FormData, Depends(admin_form)]
) -> Response:
    active = form.get("active")
    if active not in ("true", "false"):
        raise HTTPException(422, "Choose whether to enable or disable the code.")
    qr = find_code(session, code)
    qr.is_active = active == "true"
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/codes/{code}/reassign")
def reassign(
    code: str, session: DatabaseSession, form: Annotated[FormData, Depends(admin_form)]
) -> Response:
    value = form.get("video_id")
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise HTTPException(422, "Choose a video.")
    video_id = int(value)
    if not 0 < video_id <= 2**31 - 1 or session.get(Video, video_id) is None:
        raise HTTPException(404, "Video not found.")
    qr = find_code(session, code)
    qr.video_id = video_id
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@router.get("/codes/{code}/qr/{extension}", dependencies=[Depends(require_admin)])
def download_qr(
    request: Request, code: str, extension: str, session: DatabaseSession
) -> Response:
    media_type = QR_MEDIA_TYPES.get(extension)
    if media_type is None:
        raise HTTPException(404, "QR image format not found.")
    find_code(session, code)
    url = video_url(request.app.state.settings.base_url, code)
    return Response(
        render_qr_images(url)[extension],
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{code}.{extension}"',
            "Cache-Control": "no-store",
        },
    )
