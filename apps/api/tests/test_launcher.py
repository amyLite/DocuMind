import errno
from unittest.mock import Mock, call

import pytest

from apps.api import __main__ as launcher


def test_busy_ports_fall_back_on_loopback(monkeypatch):
    busy = OSError(errno.EADDRINUSE, "in use")
    listener = object()
    create = Mock(side_effect=[busy, busy, listener])
    monkeypatch.setattr(launcher.socket, "create_server", create)
    assert launcher.bind_local(None) is listener
    assert create.call_args_list == [call(("127.0.0.1", p)) for p in (8000, 8001, 8002)]


def test_explicit_port_never_moves(monkeypatch):
    create = Mock(side_effect=OSError(errno.EADDRINUSE, "in use"))
    monkeypatch.setattr(launcher.socket, "create_server", create)
    with pytest.raises(SystemExit, match="Port 9000 is busy"):
        launcher.bind_local(9000)
    create.assert_called_once_with(("127.0.0.1", 9000))


def test_permission_error_is_not_a_port_conflict(monkeypatch):
    create = Mock(side_effect=PermissionError(errno.EACCES, "denied"))
    monkeypatch.setattr(launcher.socket, "create_server", create)
    with pytest.raises(PermissionError):
        launcher.bind_local(None)
    create.assert_called_once()
