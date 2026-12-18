"""Developer setup from a source checkout, before SDK dependencies are installed."""

from pathlib import Path
from runpy import run_path

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    run_path(str(root / "src/documind_extract/installer.py"))["main"](checkout=root)
