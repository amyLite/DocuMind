"""Offline contracts for the standalone and package-index install paths."""

import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from benchmarks.artifacts import build_installer
from documind_extract import installer


@pytest.mark.parametrize(
    ("system", "machine", "runtime"),
    [
        ("Windows", "AMD64", "cpu"),
        ("Linux", "x86_64", "cpu"),
        ("Linux", "aarch64", "cpu"),
        ("Darwin", "arm64", "metal"),
    ],
)
def test_runtime_selection(system, machine, runtime):
    assert installer.backend(system, machine) == runtime


@pytest.mark.parametrize("system,machine", [("Windows", "win32"), ("Darwin", "x86_64")])
def test_unsupported_runtime_reports_core_option(system, machine):
    with pytest.raises(ValueError, match="pip install documind-extract"):
        installer.backend(system, machine)


def test_bundle_installs_its_own_wheel_without_a_checkout(tmp_path, monkeypatch):
    wheel = tmp_path / "documind_extract-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as package:
        package.write(installer.__file__, "documind_extract/installer.py")
    payload = wheel.read_bytes()
    bundle = build_installer(wheel)
    wheel.unlink()
    help_text = subprocess.check_output(
        [sys.executable, "-I", bundle, "--help"], cwd=tmp_path, text=True
    )
    assert "--venv" in help_text
    installed = []

    def install(env, sdk):
        (target,) = sdk
        installed.append((env, Path(target).read_bytes()))

    env = tmp_path / "my environment"
    monkeypatch.setattr(sys, "argv", ["setup", "--venv", str(env)])
    monkeypatch.setattr(installer, "install", install)
    installer.main(archive=bundle)
    assert installed == [(env, payload)]


def test_tool_runner_installs_matching_version_in_persistent_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "argv", ["documind-install"])
    monkeypatch.setattr(installer, "version", lambda _: "1.2.3")
    calls = []
    monkeypatch.setattr(installer, "install", lambda env, sdk: calls.append((env, sdk)))
    installer.main()
    assert calls == [(tmp_path / ".documind" / "venv", ["documind-extract==1.2.3"])]


def test_never_repurpose_nonempty_directory(tmp_path):
    (tmp_path / "invoice.txt").write_text("example")
    with pytest.raises(ValueError, match="empty directory"):
        installer.create_environment(tmp_path)


@pytest.mark.parametrize("code", [0xC000001D, -1073741795])
def test_windows_unsupported_instruction_rebuilds_only_runtime_and_rechecks(monkeypatch, code):
    from unittest.mock import Mock

    monkeypatch.setattr(installer.platform, "system", lambda: "Windows")
    runner = Mock(side_effect=[subprocess.CalledProcessError(code, "probe"), None, None])
    monkeypatch.setattr(subprocess, "run", runner)
    installer.verify_runtime(Path("python.exe"))
    first, build, retry = runner.call_args_list
    assert first == retry
    assert "--no-deps" in build.args[0]
    assert installer.RUNTIME_SOURCE in build.args[0]
    assert "-DGGML_NATIVE=OFF" in build.kwargs["env"]["CMAKE_ARGS"]
    assert "-DGGML_AVX2=OFF" in build.kwargs["env"]["CMAKE_ARGS"]


@pytest.mark.parametrize("system,code", [("Windows", 1), ("Linux", 0xC000001D)])
def test_other_setup_failures_propagate_without_rebuild(monkeypatch, system, code):
    from unittest.mock import Mock

    monkeypatch.setattr(installer.platform, "system", lambda: system)
    runner = Mock(side_effect=subprocess.CalledProcessError(code, "probe"))
    monkeypatch.setattr(subprocess, "run", runner)
    with pytest.raises(subprocess.CalledProcessError):
        installer.verify_runtime(Path("python"))
    assert runner.call_count == 1
