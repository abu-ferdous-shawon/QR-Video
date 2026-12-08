import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import QRCode


def generate_code(session: Session) -> str:
    """Return an unused code candidate for the caller to insert."""
    while True:
        # Six random bytes encode to eight URL-safe characters without padding.
        code = secrets.token_urlsafe(6)
        existing_code = session.scalar(select(QRCode.code).where(QRCode.code == code))
        if existing_code is None:
            return code
