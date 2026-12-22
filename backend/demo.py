"""A separate Uvicorn entry point for the synthetic documents."""
import hashlib
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile


def create_app():
    # The registry and model adapters read their configuration at import time.
    if "backend.store" in sys.modules:
        raise RuntimeError("Start the demo in a separate process with run.ps1 -Demo")
    root = Path(__file__).resolve().parents[1]
    data = Path(os.getenv("RETAIL_DATA", root / "data")) / "demo"
    os.environ.pop("RETAIL_POSTGRES", None)
    os.environ.update(RETAIL_DATA=str(data), RETAIL_ENGINE="off", RETAIL_RERANK="no")

    from backend.app import app
    from backend.ingest import ingest, normalize
    from backend.store import ROLES

    examples = sorted((root / "examples").glob("*.md"))
    if not examples:
        raise RuntimeError("No Markdown documents in examples/")
    buffer = BytesIO()
    presets = {}
    with ZipFile(buffer, "w") as archive:
        for path in examples:
            text = normalize(path.read_text(encoding="utf-8"))
            archive.writestr(path.name, text)
            key = hashlib.sha256(text.encode()).hexdigest()[:16]
            presets[key] = {
                "status": "live",
                "starts": "2020-01-01",
                "roles": [role for role in ROLES if role != "dataset"],
                "owner": "Учебный магазин",
                "edition": "Учебная",
                "topic": "Учебные примеры",
            }
    ingest(buffer, presets=presets)
    app.state.demo = True
    return app
