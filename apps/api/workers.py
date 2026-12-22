"""One isolated job at a time. Never use an uploaded filename as a path."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import psutil
from fastapi import HTTPException, Request
from pydantic import ValidationError

from documind_extract import ScanResult

TIMEOUT = 60
INTERACTIVE_SECONDS = 5
MAX_RSS = 1_500_000_000
MAX_AI_RSS = 2_500_000_000
ROOT = Path(tempfile.gettempdir()) / f"documind-{os.getuid()}"
ERRORS = {
    13: (413, "The document exceeds the page, byte or pixel limit."),
    22: (422, "Use a readable, unencrypted document of the selected type."),
    23: (
        422,
        "The selected type conflicts with this file. Try Auto-detect or choose another type.",
    ),
    24: (422, "This document type is disabled."),
    25: (
        422,
        "Use one passport, identity page first. Make sure the same passport number "
        "is clear on the back, or upload the identity page alone.",
    ),
    53: (503, "OCR is unavailable. Install the ocr extra and verify its local models."),
}


def prepare() -> None:
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
        raise RuntimeError("Unsafe worker directory")
    for path in ROOT.glob("job-*"):
        if not path.is_symlink() and path.is_dir() and time.time() - path.stat().st_mtime > TIMEOUT:
            shutil.rmtree(path)


def _children(process: psutil.Process) -> list[psutil.Process]:
    # Restricted systems may allow inspecting our worker but deny process lists.
    try:
        return process.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied, PermissionError):
        return []


async def scan(
    request: Request,
    data: bytes,
    kind: str,
    locale: str,
    ocr: bool,
    ai: str = "off",
    preview: Callable[[ScanResult], None] | None = None,
) -> ScanResult:
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="job-") as work:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "SYSTEMROOT") if key in os.environ}
        env.update(HOME=work, TMPDIR=work, TMP=work, TEMP=work, OPENBLAS_NUM_THREADS="1")
        env["DOCUMIND_DOCUMENT_TYPES"] = ",".join(sorted(request.app.state.kinds))
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(Path(__file__).with_name("worker.py")),
            kind,
            locale,
            "ocr" if ocr else "native",
            "stream" if preview else ai,
            limit=1_800_001,
            cwd=work,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

        async def exchange() -> bytes:
            if not preview:
                return (await proc.communicate(data))[0]
            assert proc.stdin and proc.stdout
            proc.stdin.write(data)
            await proc.stdin.drain()
            proc.stdin.close()
            try:
                first = await proc.stdout.readline()
                if first.endswith(b"\n"):
                    preview(_decode(first[:-1]))
                    try:
                        first = await asyncio.wait_for(proc.stdout.readline(), INTERACTIVE_SECONDS)
                    except TimeoutError:
                        raise HTTPException(504, "Local check timed out.") from None
            except ValueError:
                raise HTTPException(413, "Scan result is too large for local review.") from None
            await proc.wait()
            return first

        task = asyncio.create_task(exchange())
        try:
            async with asyncio.timeout(TIMEOUT):
                process = psutil.Process(proc.pid)
                while not task.done():
                    await asyncio.wait([task], timeout=0.1)
                    if not preview and await request.is_disconnected():
                        raise HTTPException(499, "Scan cancelled.")
                    try:
                        if ai == "auto":
                            # A model failure must leave the original scan available.
                            for child in _children(process):
                                try:
                                    if child.memory_info().rss > MAX_AI_RSS:
                                        child.kill()
                                except psutil.NoSuchProcess:
                                    continue
                        if process.memory_info().rss > MAX_RSS:
                            raise HTTPException(413, "Document exceeds the worker memory limit.")
                    except psutil.NoSuchProcess:
                        break
                output = await task
        except TimeoutError:
            raise HTTPException(504, "Scan exceeded 60 seconds.") from None
        finally:
            if proc.returncode is None:
                try:
                    if ai == "auto":
                        try:
                            for child in _children(psutil.Process(proc.pid)):
                                child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    proc.kill()
                except ProcessLookupError:
                    pass
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if proc.stdout:
                while await proc.stdout.read(65536):
                    pass
            await proc.wait()
        if proc.returncode:
            status, message = ERRORS.get(proc.returncode, (422, "Unable to process this document."))
            raise HTTPException(status, message)
        return _decode(output)


def _decode(output: bytes) -> ScanResult:
    if len(output) > 1_800_000:
        raise HTTPException(413, "Scan result is too large for local review.")
    try:
        return ScanResult.model_validate_json(output)
    except ValidationError:
        # A fresh worker can load a newer SDK than the running API. Validation
        # errors include document contents, so keep them out of server logs.
        raise HTTPException(
            503,
            "Incompatible scan result. Restart the local DocuMind server and reload the page.",
        ) from None


async def events(request: Request, data: bytes, kind: str, locale: str, ocr: bool):
    """Stream at most one preview followed by the final scan or a safe error."""
    slot = request.app.state.slot
    if slot.locked():
        yield '{"phase":"error","detail":"Scanner busy. Try again in a moment."}\n'
        return
    async with slot:
        queue: asyncio.Queue[tuple[str, ScanResult | HTTPException]] = asyncio.Queue()

        async def run():
            try:
                result = await scan(
                    request,
                    data,
                    kind,
                    locale,
                    ocr,
                    "auto",
                    lambda r: queue.put_nowait(("pending", r)),
                )
                queue.put_nowait(("done", result))
            except HTTPException as error:
                queue.put_nowait(("error", error))
            except Exception:
                queue.put_nowait(("error", HTTPException(503, "Local scanner unavailable.")))

        task = asyncio.create_task(run())
        try:
            while True:
                phase, value = await queue.get()
                if isinstance(value, HTTPException):
                    yield (
                        json.dumps(
                            {
                                "phase": "timeout" if value.status_code == 504 else "error",
                                "detail": value.detail,
                            }
                        )
                        + "\n"
                    )
                    return
                yield '{"phase":"' + phase + '","scan":' + value.model_dump_json() + "}\n"
                if phase == "done":
                    return
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
