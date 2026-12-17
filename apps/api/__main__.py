"""Start the local checkout on one loopback origin."""

import argparse
import errno
import socket

import uvicorn

from .main import WEB, app

HOST = "127.0.0.1"


def bind_local(port: int | None) -> socket.socket:
    """Reserve the first free port and keep it bound until Uvicorn takes over."""
    for candidate in range(8000, 8011) if port is None else (port,):
        try:
            return socket.create_server((HOST, candidate))
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
    if port is not None:
        raise SystemExit(f"Port {port} is busy. Omit --port to select a free port.")
    raise SystemExit("Ports 8000–8010 are busy. Choose a different port with --port.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, help="Use this port only (default: try 8000–8010)")
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not (WEB / "index.html").is_file():
        raise SystemExit(
            "Build the review app first. Run python -m apps.api.schema, "
            "npm --prefix apps/web ci, then npm --prefix apps/web run build."
        )
    with bind_local(args.port) as listener:
        port = listener.getsockname()[1]
        config = uvicorn.Config(app, host=HOST, port=port, access_log=False, proxy_headers=False)
        print(f"Open DocuMind at http://{HOST}:{port}", flush=True)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
