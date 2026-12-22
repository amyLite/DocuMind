"""Install DocuMind, the platform runtime and verified Qwen weights together."""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
import venv
import zipfile
from importlib.metadata import version
from pathlib import Path

RUNTIME = "llama-cpp-python==0.3.38"
WINDOWS_ILLEGAL_INSTRUCTION = 0xC000001D
RUNTIME_SOURCE = (
    "https://files.pythonhosted.org/packages/6c/50/"
    "e3eba8a25c3927659da15d80bdc3f5ce8692f4f7cda16eeabde5185e1164/"
    "llama_cpp_python-0.3.38.tar.gz"
    "#sha256=0570c9736b5e2a239b651da18687238eeba7fc2369dcdfd8cbb009dc1321e23f"
)


def backend(system: str, machine: str) -> str:
    arch = machine.lower()
    if system == "Darwin" and arch == "arm64":
        return "metal"
    if system == "Windows" and arch in {"amd64", "x86_64"}:
        return "cpu"
    if system == "Linux" and arch in {"x86_64", "aarch64", "arm64"}:
        return "cpu"
    raise ValueError(
        f"No supported prebuilt model runtime for {system} {machine}. "
        "Use Windows x64, Linux x64/ARM64 or an Apple Silicon Mac with native Python. "
        "The lightweight SDK is available separately with python -m pip install documind-extract."
    )


def create_environment(env: Path) -> Path:
    if not (env / "pyvenv.cfg").is_file():
        if env.exists() and (not env.is_dir() or any(env.iterdir())):
            raise ValueError(f"{env} is not a virtual environment. Choose an empty directory.")
        venv.create(env, with_pip=True)
    return env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def verify_runtime(python: Path) -> None:
    """Retry only an incompatible Windows CPU wheel, preserving verified weights."""
    probe = [str(python), "-I", "-m", "documind_extract.local_model"]
    try:
        subprocess.run(probe, check=True)
        return
    except subprocess.CalledProcessError as exc:
        if (
            platform.system() != "Windows"
            or exc.returncode & 0xFFFFFFFF != WINDOWS_ILLEGAL_INSTRUCTION
        ):
            raise
    print(
        "The Windows wheel used an unsupported CPU instruction. Building the same "
        "runtime from source. This requires Visual Studio Build Tools with Desktop "
        "development with C++ and the Windows SDK.",
        flush=True,
    )
    flags = " ".join(
        f"-DGGML_{feature}=OFF"
        for feature in ("NATIVE", "SSE42", "AVX", "AVX2", "BMI2", "FMA", "F16C")
    )
    subprocess.run(
        [
            python,
            "-I",
            "-m",
            "pip",
            "install",
            "--force-reinstall",
            "--no-deps",
            "--no-cache-dir",
            RUNTIME_SOURCE,
        ],
        env={**os.environ, "CMAKE_ARGS": flags},
        check=True,
    )
    subprocess.run(probe, check=True)


def install(env: Path, sdk: list[str]) -> None:
    # A 64-bit Windows host can run 32-bit Python. Check the interpreter's platform.
    machine = (
        sysconfig.get_platform().removeprefix("win-")
        if sys.platform == "win32"
        else platform.machine()
    )
    runtime = backend(platform.system(), machine)
    python = create_environment(env)
    wheels = f"https://abetlen.github.io/llama-cpp-python/whl/{runtime}/llama-cpp-python/"
    print(f"Installing DocuMind and the {runtime} runtime in {env}", flush=True)
    subprocess.run(
        [
            python,
            "-I",
            "-m",
            "pip",
            "install",
            "--only-binary=llama-cpp-python",
            "--find-links",
            wheels,
            RUNTIME,
            *sdk,
        ],
        check=True,
    )
    verify_runtime(python)
    print(f"Setup complete. Python environment: {env}")
    cli = python.with_name("documind.exe" if sys.platform == "win32" else "documind")
    print(f"DocuMind CLI: {cli}")


def main(*, checkout: Path | None = None, archive: Path | None = None) -> None:
    default = checkout / ".venv" if checkout else Path.home() / ".documind" / "venv"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--venv", type=Path, default=default, help=f"Install into PATH (default {default})"
    )
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - standalone bootstrap runs before pip
        parser.error("Use Python 3.11 or newer.")
    env = args.venv.expanduser().absolute()
    try:
        if checkout:
            install(env, ["-e", str(checkout)])
        elif archive:
            # Unpack only our wheel. The installer and checkout can be removed afterward.
            with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as bundle:
                (name,) = [n for n in bundle.namelist() if n.endswith(".whl")]
                wheel = Path(tmp) / Path(name).name
                wheel.write_bytes(bundle.read(name))
                install(env, [str(wheel)])
        else:
            # A tool runner such as uvx uses a temporary environment. Install the
            # matching SDK persistently alongside the runtime and weights.
            install(env, [f"documind-extract=={version('documind-extract')}"])
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Could not set up DocuMind: {exc}") from None
