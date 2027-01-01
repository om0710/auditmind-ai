"""Refuse oversized requests while they arrive, before anything is parsed or written to disk."""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import problem

FORM_OVERHEAD = 64 * 1024


class _TooLarge(Exception):
    pass


class BodyLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = get_settings().max_upload_bytes + FORM_OVERHEAD
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await problem(413, "Request is too large")(scope, receive, send)
        received, started, exceeded = 0, False, False

        async def limited() -> Message:  # also covers bodies that declare no length
            nonlocal received, exceeded
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                exceeded = True
                raise _TooLarge
            return message

        async def tracked(message: Message) -> None:
            nonlocal started
            if exceeded:
                return  # whatever the app made of the cut-off body is replaced by a 413
            started = True
            await send(message)

        try:
            await self.app(scope, limited, tracked)
        except Exception:
            if not exceeded:
                raise
        if exceeded and not started:
            await problem(413, "Request is too large")(scope, receive, send)
