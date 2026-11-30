import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.main import create_app  # noqa: E402

destination = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
destination.write_text(json.dumps(create_app().openapi(), indent=2), encoding="utf-8")
print(destination)
