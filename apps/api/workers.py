"""One isolated job at a time. Never use an uploaded filename as a path."""

import asyncio
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import psutil
from fastapi import HTTPException, Request
from pydantic import ValidationError

from documind_extract import ScanResult

TIMEOUT = 60
MAX_RSS = 1_500_000_000
ROOT = Path(tempfile.gettempdir()) / f"documind-{os.getuid()}"
ERRORS = {
    13: (413, "The document exceeds the page, byte or pixel limit."),
    22: (422, "Use a readable, unencrypted English invoice or bank statement."),
    53: (503, "OCR is unavailable. Install the ocr extra and verify its local models."),
}


def prepare() -> None:
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
        raise RuntimeError("Unsafe worker directory")
    for path in ROOT.glob("job-*"):
        if not path.is_symlink() and path.is_dir() and time.time() - path.stat().st_mtime > TIMEOUT:
            shutil.rmtree(path)


async def scan(request: Request, data: bytes, kind: str, locale: str, ocr: bool) -> ScanResult:
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="job-") as work:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "SYSTEMROOT") if key in os.environ}
        env.update(HOME=work, TMPDIR=work, TMP=work, TEMP=work, OPENBLAS_NUM_THREADS="1")
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(Path(__file__).with_name("worker.py")),
            kind,
            locale,
            "ocr" if ocr else "native",
            cwd=work,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        task = asyncio.create_task(proc.communicate(data))
        try:
            async with asyncio.timeout(TIMEOUT):
                process = psutil.Process(proc.pid)
                while not task.done():
                    await asyncio.wait([task], timeout=0.1)
                    if await request.is_disconnected():
                        raise HTTPException(499, "Scan cancelled.")
                    try:
                        if process.memory_info().rss > MAX_RSS:
                            raise HTTPException(413, "Document exceeds the worker memory limit.")
                    except psutil.NoSuchProcess:
                        break
                output, _ = await task
        except TimeoutError:
            raise HTTPException(504, "Scan exceeded 60 seconds.") from None
        finally:
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            await proc.wait()
            await asyncio.gather(task, return_exceptions=True)
        if proc.returncode:
            status, message = ERRORS.get(proc.returncode, (422, "Unable to process this document."))
            raise HTTPException(status, message)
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
