"""Generate the browser client's OpenAPI input from this checkout."""

from .main import WEB, app

if __name__ == "__main__":
    import json

    (WEB.parent / "openapi.json").write_text(json.dumps(app.openapi()), encoding="utf-8")
