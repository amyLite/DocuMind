"""Install Qwen explicitly during setup. Scans use only the local path and integrity check."""

import hashlib
import shutil
import ssl
import sys
import tempfile
from contextlib import closing
from http.client import HTTPException
from importlib import import_module
from pathlib import Path
from urllib.request import urlopen

FILENAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
URL = f"https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/{REVISION}/{FILENAME}"
SIZE = 1_117_320_736
SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"


def model_path() -> Path:
    """The environment owns its weights, even when a scan runs with a temporary HOME."""
    return Path(sys.prefix) / "share" / "documind" / "models" / FILENAME


def verified(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size != SIZE:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == SHA256


def install(path: Path) -> None:
    if verified(path):
        print("Reusing verified Qwen weights.", flush=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(path.parent).free < SIZE:
        raise OSError("Free at least 1.12 GB for the Qwen model and rerun setup.")
    print("Downloading Qwen2.5-1.5B-Instruct Q4_K_M (1.12 GB) from Hugging Face.", flush=True)
    context = ssl.create_default_context()
    # Python.org macOS builds may have no default trust roots.
    if sys.platform == "darwin" and not context.get_ca_certs():
        context.load_verify_locations("/etc/ssl/cert.pem")
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        candidate = Path(staging) / FILENAME
        with urlopen(URL, timeout=90, context=context) as source, candidate.open("xb") as target:
            received = 0
            digest = hashlib.sha256()
            while chunk := source.read(1024 * 1024):
                received += len(chunk)
                if received > SIZE:
                    raise ValueError("Qwen download exceeds its expected size.")
                digest.update(chunk)
                target.write(chunk)
                if received % (100 * 1024 * 1024) == 0:
                    print(f"Downloaded {received / SIZE:.0%}", flush=True)
        if received != SIZE or digest.hexdigest() != SHA256:
            raise ValueError("Qwen download failed size or SHA-256 verification.")
        candidate.replace(path)


def main() -> None:
    runtime = import_module("llama_cpp")
    path = model_path()
    install(path)
    print("Checking the local model with a short offline prompt.", flush=True)
    with closing(
        runtime.Llama(model_path=str(path), n_ctx=128, n_threads=2, verbose=False)
    ) as model:
        result = model.create_completion(prompt="1 + 1 =", max_tokens=1, temperature=0)
        if not result.get("choices"):
            raise RuntimeError("The local runtime did not return a completion")
    print(f"Verified Qwen and local inference at {path}")


def run_setup() -> None:
    from .installer import WINDOWS_ILLEGAL_INSTRUCTION

    try:
        main()
    except (OSError, HTTPException, ValueError, RuntimeError, ImportError) as exc:
        # ctypes can turn a native Windows fault into OSError instead of
        # terminating the child process. Preserve its status for the installer.
        code = getattr(exc, "winerror", None)
        if (
            sys.platform == "win32"
            and code is not None
            and code & 0xFFFFFFFF == WINDOWS_ILLEGAL_INSTRUCTION
        ):
            raise SystemExit(WINDOWS_ILLEGAL_INSTRUCTION - (1 << 32)) from None
        raise SystemExit(f"Model setup failed: {exc}. Rerun the DocuMind installer.") from None


if __name__ == "__main__":
    run_setup()
