"""One ID per HTTP request: on every log line written while it is handled, and in the
`X-Request-ID` response header, so a reported failure can be found in the log.

The ID is always made here. One sent by the client is ignored: it would let anyone write what
they like into the log, or make two requests look like one.
"""

import uuid

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var

HEADER = "X-Request-ID"


class RequestIdMiddleware:
    """A plain ASGI middleware: it runs in the same task as the endpoint, so the context variable
    is seen by everything the request does (and by Uvicorn's access line)."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)

        token = request_id_var.set(request_id)
        await self._app(scope, receive, send_with_id)
        # Reset only after a request that ended normally. After an unhandled error the 500 answer
        # and Uvicorn's traceback line are written further out, in this same task, and should
        # carry the ID too; the task ends with the request.
        request_id_var.reset(token)


async def _unexpected_error(request: Request, exc: Exception) -> Response:
    """The answer to an unhandled error: Starlette's own text and status, plus the ID. Starlette
    sends it from outside the middleware above, and raises the error again afterwards."""
    request_id = getattr(request.state, "request_id", None)
    headers = {HEADER: request_id} if request_id else None
    return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)


def add_request_ids(app: FastAPI) -> None:
    """Call after the other middleware is added: the one added last is the outermost."""
    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(Exception, _unexpected_error)
