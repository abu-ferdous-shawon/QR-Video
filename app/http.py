import json
import logging
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send


logger = logging.getLogger("uvicorn.error")
CSP = (
    "default-src 'none'; style-src 'self'; media-src 'self'; img-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


class HTTPMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = perf_counter()
        status = None
        error_type = None

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                # FastAPI's built-in documentation uses external assets and inline scripts.
                if scope["path"] not in {"/docs", "/redoc", "/docs/oauth2-redirect"}:
                    headers["Content-Security-Policy"] = CSP
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception as error:
            error_type = type(error).__name__
            if status is not None:
                raise
            request = Request(scope, receive)
            response = request.app.state.templates.TemplateResponse(
                request, "server_error.html", status_code=500, headers={"Cache-Control": "no-store"}
            )
            await response(scope, receive, send_with_headers)
        finally:
            endpoint = scope.get("endpoint")
            event = {
                "event": "http_request",
                "method": scope["method"],
                "endpoint": getattr(endpoint, "__name__", None),
                "status": status or 500,
                "duration_ms": round((perf_counter() - start) * 1000, 2),
            }
            if error_type:
                event["error_type"] = error_type
            logger.log(logging.ERROR if error_type else logging.INFO, json.dumps(event))
