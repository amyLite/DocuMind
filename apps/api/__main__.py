"""Start the local checkout on one loopback origin."""

import uvicorn

from .main import WEB, app

if __name__ == "__main__":
    if not (WEB / "index.html").is_file():
        raise SystemExit(
            "Build the review app first. Run python -m apps.api.schema, "
            "npm --prefix apps/web ci, then npm --prefix apps/web run build."
        )
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, proxy_headers=False)
