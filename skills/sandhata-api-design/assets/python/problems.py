"""One error shape for the whole API: application/problem+json (RFC 9457), with a request ID."""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, Final
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

TYPE_BASE: Final = "https://api.example.com/problems/"  # ADAPT: a page for each type
REQUEST_ID_HEADER: Final = "X-Request-Id"

_SCHEMA: Final = {
    "type": "object",
    "required": ["type", "title", "status", "request_id"],
    "properties": {
        "type": {"type": "string", "description": "What clients decide on"},
        "title": {"type": "string"},
        "status": {"type": "integer"},
        "detail": {"type": "string", "description": "For people. The text can change"},
        "request_id": {"type": "string"},
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["in", "field", "code", "detail"],
                "properties": {
                    "in": {"type": "string"},
                    "field": {"type": "string"},
                    "code": {"type": "string"},
                    "detail": {"type": "string"},
                },
            },
        },
    },
}
_CONTENT: Final = {"application/problem+json": {"schema": _SCHEMA}}

# FastAPI(responses=PROBLEM_RESPONSES) documents these errors for every route. Without it, the
# schema promises FastAPI's own 422 body, which this module replaces.
PROBLEM_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    "4XX": {"description": "The request can't be carried out", "content": _CONTENT},
    "5XX": {"description": "Our fault; try again later", "content": _CONTENT},
}


class ProblemError(Exception):
    """Raise this for an error that clients may need to tell apart from others.

    `code` is part of the contract. `detail` is shown to the caller: no names of tables, hosts or
    other tenants, and no text of another exception.
    """

    def __init__(
        self,
        status: HTTPStatus,
        code: str,
        title: str,
        detail: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.headers = headers


def _response(
    request: Request,
    status: int,
    title: str,
    *,
    type_: str = "about:blank",
    detail: str | None = None,
    headers: Mapping[str, str] | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": type_,
        "title": title,
        "status": status,
        "request_id": request.state.request_id,
    }
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return JSONResponse(
        body, status, headers=headers, media_type="application/problem+json"
    )


async def _on_problem(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ProblemError)  # noqa: S101 - registered for this type only
    return _response(
        request,
        exc.status,
        exc.title,
        type_=TYPE_BASE + exc.code,
        detail=exc.detail,
        headers=exc.headers,
    )


async def _on_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101 - registered for this type only
    known = exc.status_code in set(HTTPStatus)
    title = HTTPStatus(exc.status_code).phrase if known else "Error"
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != title else None
    return _response(
        request, exc.status_code, title, detail=detail, headers=exc.headers
    )


async def _on_invalid_request(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for this type only
    # The error also holds the input, which can be a password. Leave it out.
    errors = [
        {
            "in": str(error["loc"][0]),
            "field": ".".join(str(part) for part in error["loc"][1:]),
            "code": error["type"],
            "detail": error["msg"],
        }
        for error in exc.errors()
    ]
    only_headers = all(error["in"] == "header" for error in errors)
    return _response(
        request,
        HTTPStatus.BAD_REQUEST if only_headers else HTTPStatus.UNPROCESSABLE_ENTITY,
        "The request isn't valid",
        type_=TYPE_BASE + "invalid-request",
        errors=errors,
    )


async def _on_crash(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "Unhandled error in request %s", request.state.request_id, exc_info=exc
    )
    return _response(
        request,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        "Something went wrong on our side",
        type_=TYPE_BASE + "internal-error",
    )


class ProblemMiddleware:
    """Give each request an ID of our own, and turn a crash into an answer.

    Starlette's own place for crashes is outside all middleware, so a browser app wouldn't get the
    CORS headers with them, and couldn't read the answer or its request ID.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = False

        async def send_with_id(message: Message) -> None:
            nonlocal started
            started = True
            if message["type"] in {
                "http.response.start",
                "websocket.http.response.start",
            }:
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            if started or scope["type"] == "websocket":
                raise  # too late for another answer; the server logs it and closes
            request = Request(scope)
            answer = _on_problem if isinstance(exc, ProblemError) else _on_crash
            await (await answer(request, exc))(scope, receive, send_with_id)


def install(app: FastAPI) -> None:
    """Add the handlers and the middleware. The order of the calls matters.

    Before this: middleware that can raise a ProblemError, such as a rate limit. After this:
    CORSMiddleware, so that errors get its headers too. (It refuses a preflight in plain text.)
    """
    app.add_middleware(ProblemMiddleware)
    app.add_exception_handler(ProblemError, _on_problem)
    app.add_exception_handler(HTTPException, _on_http_exception)
    app.add_exception_handler(RequestValidationError, _on_invalid_request)
