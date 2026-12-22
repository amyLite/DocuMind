"""Use tiny stand-ins for model downloads. The test suite stays offline."""

import hashlib
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from documind_extract import local_model

DATA = b"verified test payload"


@pytest.fixture
def asset(tmp_path, monkeypatch):
    monkeypatch.setattr(local_model, "SIZE", len(DATA))
    monkeypatch.setattr(local_model, "SHA256", hashlib.sha256(DATA).hexdigest())
    return tmp_path / "models" / "test.gguf"


def test_install_reuses_verified_model_and_repairs_corruption(asset, monkeypatch):
    download = Mock(side_effect=lambda *args, **kwargs: BytesIO(DATA))
    monkeypatch.setattr(local_model, "urlopen", download)
    local_model.install(asset)
    assert asset.read_bytes() == DATA
    local_model.install(asset)
    assert download.call_count == 1
    assert download.call_args.args == (local_model.URL,)
    asset.write_bytes(b"?" * len(DATA))
    local_model.install(asset)
    assert download.call_count == 2
    assert local_model.verified(asset)


@pytest.mark.parametrize("payload", [b"", DATA[:-1], DATA + b"x", b"?" * len(DATA)])
def test_failed_verification_keeps_existing_file_and_cleans_staging(asset, monkeypatch, payload):
    asset.parent.mkdir()
    asset.write_bytes(b"existing")
    monkeypatch.setattr(local_model, "urlopen", Mock(return_value=BytesIO(payload)))
    with pytest.raises(ValueError):
        local_model.install(asset)
    assert asset.read_bytes() == b"existing"
    assert list(asset.parent.iterdir()) == [asset]


def test_disk_space_checked_before_downloading(asset, monkeypatch):
    monkeypatch.setattr(local_model.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    download = Mock()
    monkeypatch.setattr(local_model, "urlopen", download)
    with pytest.raises(OSError, match="Free at least"):
        local_model.install(asset)
    download.assert_not_called()


def test_interrupted_download_does_not_leave_a_partial_model(asset, monkeypatch):
    response = Mock()
    response.read.side_effect = [DATA[:3], TimeoutError]
    monkeypatch.setattr(local_model, "urlopen", Mock(return_value=nullcontext(response)))
    with pytest.raises(TimeoutError):
        local_model.install(asset)
    assert list(asset.parent.iterdir()) == []


@pytest.mark.parametrize("choices", [[], [{"text": "2"}]])
def test_setup_checks_inference_and_releases_runtime(asset, monkeypatch, choices):
    runtime = Mock()
    model = runtime.Llama.return_value
    model.create_completion.return_value = {"choices": choices}
    monkeypatch.setattr(local_model, "import_module", lambda _: runtime)
    monkeypatch.setattr(local_model, "model_path", lambda: asset)
    monkeypatch.setattr(local_model, "urlopen", Mock(return_value=BytesIO(DATA)))
    if choices:
        local_model.main()
    else:
        with pytest.raises(RuntimeError, match="completion"):
            local_model.main()
    assert local_model.verified(asset)
    assert runtime.Llama.call_args.kwargs["model_path"] == str(asset)
    model.close.assert_called_once()


def test_windows_probe_preserves_illegal_instruction_status(monkeypatch):
    failure = OSError("unsupported CPU instruction")
    failure.winerror = -1073741795
    monkeypatch.setattr(local_model.sys, "platform", "win32")
    monkeypatch.setattr(local_model, "main", Mock(side_effect=failure))
    with pytest.raises(SystemExit) as exit_info:
        local_model.run_setup()
    assert exit_info.value.code == -1073741795
