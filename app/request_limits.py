"""ASGI request-body limits for the upload endpoint."""
from __future__ import annotations

import json


class _RequestBodyTooLarge(Exception):
    pass


class UploadRequestSizeLimitMiddleware:
    """Reject oversized multipart bodies before Starlette parses file parts.

    The route still enforces the exact file payload limit while copying the
    UploadFile in chunks. This middleware additionally caps multipart overhead
    and requests sent without Content-Length.
    """

    def __init__(self, app, *, max_bytes: int, upload_path: str = "/api/upload"):
        self.app = app
        self.max_bytes = int(max_bytes)
        self.upload_path = upload_path

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != self.upload_path or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length) > self.max_bytes:
                    await self._reject(send)
                    return
            except ValueError:
                await self._reject(send)
                return

        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _RequestBodyTooLarge
            return message

        async def tracking_send(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _RequestBodyTooLarge:
            if response_started:
                return
            await self._reject(send)

    @staticmethod
    async def _reject(send):
        body = json.dumps(
            {"detail": "Yêu cầu tải tệp vượt quá giới hạn cho phép."},
            ensure_ascii=False,
        ).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        })
        await send({"type": "http.response.body", "body": body})
