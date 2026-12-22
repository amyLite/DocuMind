"""Loopback-only API and static React app. No database or saved sessions."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from documind_extract import (
    DOCUMENT_TYPES,
    Edit,
    Review,
    ScanResult,
    rapidocr_ready,
    review_document,
)
from documind_extract.extract.classify import enabled_types

from . import workers

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/web/dist"
SAMPLES = ROOT / "tests/fixtures/synthetic"
MAX_BYTES = 15_000_000
MAX_REVIEW = 3_000_000
HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.I)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = os.environ.get("DOCUMIND_DOCUMENT_TYPES")
    app.state.kinds = enabled_types(
        [k.strip() for k in config.split(",")] if config is not None else None
    )
    workers.prepare()
    app.state.ocr = rapidocr_ready()
    app.state.slot = asyncio.Lock()
    yield


app = FastAPI(title="DocuMind Local", lifespan=lifespan, docs_url=None, redoc_url=None)


def error(status: int, detail: str):
    return JSONResponse({"detail": detail}, status_code=status)


class LimitReviewBody:
    """Count actual received bytes before FastAPI decodes client-provided JSON."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        size = 0

        async def limited():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_REVIEW:
                raise HTTPException(413, "Review exceeds 3 MB.")
            return message

        await self.app(scope, limited if scope.get("path") == "/v1/validate" else receive, send)


app.add_middleware(LimitReviewBody)


@app.middleware("http")
async def local_only(request: Request, call_next):
    host, origin = request.headers.get("host", ""), request.headers.get("origin")
    if not HOST.fullmatch(host) or (origin and origin != f"{request.url.scheme}://{host}"):
        response = error(403, "Use the local DocuMind origin.")
    elif request.headers.get("sec-fetch-site") == "cross-site":
        response = error(403, "Cross-site requests are disabled.")
    else:
        response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Request-ID": uuid4().hex,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; "
            "object-src 'none'; "
            "img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return error(422, "Invalid request. Check the submitted fields.")


@app.get("/health/live")
async def live():
    return {"status": "ok"}


@app.get("/health/ready")
async def ready(request: Request):
    return {
        "native": True,
        "document_types": [k for k in DOCUMENT_TYPES if k in request.app.state.kinds],
        "rapidocr": request.app.state.ocr,
        "web": (WEB / "index.html").is_file(),
        "max_bytes": MAX_BYTES,
        "max_pages": 10,
        "max_megapixels": 16,
    }


class UploadParser(MultiPartParser):
    # Keep bounded multipart data in memory. Never spool a private upload to disk.
    spool_max_size = MAX_BYTES + 65536


async def bounded(request: Request, limit: int):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, "Request exceeds the size limit.")
        yield chunk


UPLOAD_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "document_type": {
                            "type": "string",
                            "enum": ["auto", *DOCUMENT_TYPES],
                        },
                        "ai": {"type": "string", "enum": ["off", "auto"]},
                        "locale": {"type": "string", "enum": ["en-US", "en-GB"]},
                    },
                }
            }
        },
    }
}


@app.post("/v1/scan", openapi_extra=UPLOAD_SCHEMA)
async def scan(request: Request, response: Response) -> ScanResult:
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(415, "Send a multipart document file.")
    slot = request.app.state.slot
    if slot.locked():
        raise HTTPException(429, "Scanner busy. Try again in a moment.")
    async with slot:
        try:
            form = await UploadParser(
                request.headers,
                bounded(request, MAX_BYTES + 65536),
                max_files=1,
                max_fields=3,
                max_part_size=256,
            ).parse()
        except (MultiPartException, ValueError):
            raise HTTPException(422, "Invalid multipart upload.") from None
        try:
            upload = form.get("file")
            ai = form.get("ai", "off")
            kind, locale = form.get("document_type", "auto"), form.get("locale", "")
            if (
                not isinstance(upload, UploadFile)
                or kind not in ("auto", *DOCUMENT_TYPES)
                or ai not in ("off", "auto")
                or locale not in ("", "en-US", "en-GB")
            ):
                raise HTTPException(
                    422, "Provide one document, a supported document type and a valid date locale."
                )
            if kind != "auto" and kind not in request.app.state.kinds:
                raise HTTPException(422, "This document type is disabled.")
            data = await upload.read(MAX_BYTES + 1)
        finally:
            await form.close()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Maximum file size is 15 MB.")
        if not data.startswith((b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise HTTPException(415, "Only PDF, PNG and JPEG files are supported.")
        if ai == "auto" and request.headers.get("accept") == "application/x-ndjson":
            return StreamingResponse(
                workers.events(request, data, kind, locale, request.app.state.ocr),
                media_type="application/x-ndjson",
            )
        result = await workers.scan(request, data, kind, locale, request.app.state.ocr, ai)
        if ai == "off" and request.headers.get("X-DocuMind-AI-Preview") == "1":
            from documind_extract.mapping import can_assist

            response.headers["X-DocuMind-AI-Eligible"] = "1" if can_assist(result) else "0"
        return result


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: ScanResult
    edits: list[Edit] = Field(max_length=256)

    @field_validator("result", mode="before")
    @classmethod
    def parse_result(cls, value):
        # Strict SDK tuples are arrays on the wire.
        return ScanResult.model_validate_json(json.dumps(value))


@app.post("/v1/validate")
async def validate(payload: ReviewRequest, request: Request) -> Review:
    if payload.result.document_type not in request.app.state.kinds:
        raise HTTPException(422, "This document type cannot be reviewed.")
    try:
        return review_document(payload.result, payload.edits)
    except (ArithmeticError, ValueError):
        raise HTTPException(
            422, "Invalid correction. Check amounts, quantities and dates."
        ) from None


@app.get("/demo/{sample}", include_in_schema=False)
async def demo(sample: str, request: Request):
    if ("bank_statement" if sample == "statement" else "invoice") not in request.app.state.kinds:
        raise HTTPException(404)
    if sample not in ("conflict", "binding", "paid", "statement"):
        raise HTTPException(404)
    return FileResponse(SAMPLES / f"{sample}.pdf", media_type="application/pdf")


app.mount("/", StaticFiles(directory=WEB, html=True, check_dir=False), name="web")
